"""Conservative, local-first same-file agent proposal gate (SPEC 018 MVP).

This module is a file-transaction adapter, not a second agent scheduler or
state store. It is for a trusted workspace, not an adversarial multi-tenant FS.
The owning runtime must enforce capability leases and remote-provider egress.
"""

from __future__ import annotations

import difflib
import hashlib
import os
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


class WeaveConflict(RuntimeError):
    """Concurrent edits cannot be composed without human/independent review."""


@dataclass(frozen=True)
class FileProposal:
    proposal_id: str
    agent_id: str
    work_order_id: str
    path: str
    base_text: str
    proposed_text: str
    requirement_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not all((self.proposal_id, self.agent_id, self.work_order_id, self.path)):
            raise ValueError("proposal, agent, work order and path are required")
        if self.proposed_text == self.base_text:
            raise ValueError("proposal does not change the file")


@dataclass(frozen=True)
class IntegrationReceipt:
    proposal_id: str
    agent_id: str
    work_order_id: str
    path: str
    status: str
    before_sha256: str
    after_sha256: str
    reason: str = ""


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _changes(base: list[str], revision: list[str]) -> list[tuple[int, int, list[str]]]:
    matcher = difflib.SequenceMatcher(None, base, revision, autojunk=False)
    return [
        (i, j, revision[k:end]) for tag, i, j, k, end in matcher.get_opcodes() if tag != "equal"
    ]


def _overlap(left: tuple[int, int, list[str]], right: tuple[int, int, list[str]]) -> bool:
    a, b, _ = left
    c, d, _ = right
    # Identical anchors conflict, as do adjacent insertions into the same gap.
    if a == b and c == d:
        return a == c
    if a == b:
        return c < a < d
    if c == d:
        return a < c < b
    return a < d and c < b


def merge_disjoint(base_text: str, current_text: str, proposed_text: str) -> str:
    """Conservatively compose line-disjoint changes relative to one base.

    This is not semantic fusion and does not prove resulting code correctness.
    """
    if current_text == base_text:
        return proposed_text
    if current_text == proposed_text:
        return current_text
    base = base_text.splitlines(keepends=True)
    current = current_text.splitlines(keepends=True)
    proposed = proposed_text.splitlines(keepends=True)
    current_changes = _changes(base, current)
    proposed_changes = _changes(base, proposed)
    new_changes = []
    for proposal in proposed_changes:
        found_identical = False
        for existing in current_changes:
            if _overlap(proposal, existing):
                if proposal == existing:
                    found_identical = True
                    break
                raise WeaveConflict("overlapping edits require independent review")
        if not found_identical:
            new_changes.append(proposal)
    if not new_changes:
        return current_text
    combined = sorted(current_changes + new_changes, key=lambda change: (change[0], change[1]))
    out: list[str] = []
    cursor = 0
    for start, end, replacement in combined:
        if start < cursor:
            raise WeaveConflict("ambiguous edit ordering")
        out.extend(base[cursor:start])
        out.extend(replacement)
        cursor = end
    out.extend(base[cursor:])
    return "".join(out)


@contextmanager
def _writer_lock(root: Path):
    """Cooperative cross-process lock; external writers must honor the gate."""
    path = root / ".weave-writer.lock"
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        if sys.platform == "win32":
            import msvcrt

            if os.fstat(fd).st_size < 1:
                os.write(fd, b"\x00")
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        if sys.platform == "win32":
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


_RESERVED = (".git", "data", ".weave-writer.lock", ".env")


def _reserved(parts: tuple[str, ...]) -> bool:
    """Nomi riservati anche travestiti: maiuscole, punti e spazi finali, flussi `:x`."""
    return any(part.split(":")[0].rstrip(". ").lower() in _RESERVED for part in parts)


class WeaveGateway:
    """Apply a pre-approved one-file proposal against an authoritative file."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("root must be a directory")

    def _target(self, relative: str) -> Path:
        item = Path(relative)
        if item.is_absolute() or not item.parts or any(x in ("..", "", ".") for x in item.parts):
            raise PermissionError("path outside workspace")
        if _reserved(item.parts):
            raise PermissionError("reserved path")
        unresolved = self.root.joinpath(item)
        if unresolved.is_symlink():
            raise PermissionError("symlink target is not allowed")
        target = unresolved.resolve()
        if not target.is_relative_to(self.root) or not target.is_file():
            raise PermissionError("target must be an existing, regular file inside workspace")
        if _reserved(target.relative_to(self.root).parts):  # il file vero, non come e' scritto
            raise PermissionError("reserved path")
        return target

    def apply(
        self,
        proposal: FileProposal,
        *,
        owner_approved: bool = False,
        expected_sha256: str | None = None,
    ) -> IntegrationReceipt:
        """Applica la proposta. Con `expected_sha256` il controllo e' stretto (CAS).

        Il file deve avere esattamente quell'impronta, verificata dentro il lock
        di scrittura; niente fusione: se e' cambiato, `WeaveConflict`.
        """
        if not owner_approved:
            raise PermissionError("an independent integration approval is required")
        if (
            len(proposal.base_text.encode("utf-8")) > 2_000_000
            or len(proposal.proposed_text.encode("utf-8")) > 2_000_000
        ):
            raise ValueError("file exceeds MVP text size")
        with _writer_lock(self.root):
            target = self._target(proposal.path)
            raw = target.read_bytes()
            if len(raw) > 2_000_000 or b"\x00" in raw:
                raise ValueError("binary or oversized file is not supported")
            current = raw.decode("utf-8")
            before = _digest(current)
            # A file written on Windows may use CRLF while proposals use LF: merge on
            # LF and restore CRLF on write. Mixed line endings are left as they are.
            crlf = (
                "\r\n" in current
                and current.count("\r") == current.count("\n") == current.count("\r\n")
                and "\r" not in proposal.base_text
                and "\r" not in proposal.proposed_text
            )
            if expected_sha256 is not None:
                if before != expected_sha256:
                    raise WeaveConflict("il file e' cambiato dopo la verifica")
                merged = proposal.proposed_text
            else:
                merged = merge_disjoint(
                    proposal.base_text,
                    current.replace("\r\n", "\n") if crlf else current,
                    proposal.proposed_text,
                )
            new_text = merged.replace("\n", "\r\n") if crlf else merged
            if new_text == current:
                return IntegrationReceipt(
                    proposal.proposal_id,
                    proposal.agent_id,
                    proposal.work_order_id,
                    proposal.path,
                    "unchanged",
                    before,
                    before,
                    "already integrated",
                )
            # Preserve file mode; never write directly over the canonical path.
            fd, tmp = tempfile.mkstemp(prefix=".weave-staging-", dir=target.parent)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(new_text.encode("utf-8"))
                    stream.flush()
                    os.fsync(stream.fileno())
                os.chmod(tmp, target.stat().st_mode)
                os.replace(tmp, target)
                if sys.platform != "win32":
                    parent_fd = os.open(target.parent, os.O_RDONLY)
                    try:
                        os.fsync(parent_fd)
                    finally:
                        os.close(parent_fd)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            return IntegrationReceipt(
                proposal.proposal_id,
                proposal.agent_id,
                proposal.work_order_id,
                proposal.path,
                "applied",
                before,
                _digest(new_text),
            )
