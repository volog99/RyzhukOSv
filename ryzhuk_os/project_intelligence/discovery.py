"""Discovery locale fail-closed: esclude prima di leggere o indicizzare."""

from __future__ import annotations

import fnmatch
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from ryzhuk_os.files import is_sensitive

from .contracts import ProjectIntelligenceError

_DEFAULT_EXCLUSIONS = (
    ".git",
    ".venv",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    ".ryzhuk",
)
_SECRET = re.compile(r"(?i)(?:api[_-]?key|password|secret|token)\s*[:=]\s*['\"]?[^\s'\"]{8,}")


@dataclass(frozen=True)
class ScanReport:
    entries: tuple
    partial: bool
    visited: tuple


@dataclass(frozen=True)
class InventoryEntry:
    path: str
    size: int
    status: str
    reason: str = ""


def safe_relative_path(root: Path, candidate: Path) -> str:
    try:
        resolved_root = root.resolve(strict=True)
        resolved = candidate.resolve(strict=True)
        return resolved.relative_to(resolved_root).as_posix()
    except (OSError, ValueError) as exc:
        raise ProjectIntelligenceError("PI_FORBIDDEN", "path escapes project root") from exc


def _inside(real_root: str, real_path: str) -> bool:
    try:
        return os.path.commonpath([real_root, real_path]) == real_root
    except ValueError:  # unita' diverse su Windows
        return False


class ProjectScanner:
    """Inventario dei file con `os.walk` (spec Progetti 3.1 e 7.1, tappa PG2).

    Le cartelle escluse si potano prima di entrarci; i collegamenti non si seguono e una
    cartella il cui `realpath` esce dalla radice (junction su Windows) o e' gia' stata vista
    non si visita; le cartelle `forbidden` (i dati di Ryzhuk OS) non si visitano mai.
    Oltre `max_files` file o `max_seconds` secondi il `ScanReport` e' `partial`.
    Nessuno stato tra due scansioni: il risultato e' tutto nel valore restituito.
    """

    def __init__(
        self,
        max_file_bytes: int = 1_000_000,
        max_files: int = 200_000,
        max_seconds: float = 120.0,
    ) -> None:
        self.max_file_bytes = max_file_bytes
        self.max_files = max_files
        self.max_seconds = max_seconds

    def scan(self, root: Path, forbidden: Iterable[Path] = ()) -> tuple[InventoryEntry, ...]:
        return self.report(root, forbidden).entries

    def report(self, root: Path, forbidden: Iterable[Path] = ()) -> ScanReport:
        root = root.resolve(strict=True)
        real_root = os.path.realpath(root)
        patterns = self._patterns(root)
        found: list[InventoryEntry] = []
        visited: list[str] = []
        started = time.monotonic()
        blocked = tuple(os.path.realpath(item) for item in forbidden)
        seen = {real_root, *blocked}
        for current, dirs, files in os.walk(root, followlinks=False):
            visited.append(current)
            if time.monotonic() - started > self.max_seconds:
                return ScanReport(tuple(found), True, tuple(visited))
            base = Path(current).relative_to(root).as_posix()
            prefix = "" if base == "." else base + "/"
            kept = []
            for name in sorted(dirs):
                full = os.path.join(current, name)
                if self._excluded(prefix + name, patterns) or os.path.islink(full):
                    continue
                # Una junction (Windows, 3.10) non e' un link per islink: si controlla il
                # realpath, che deve stare dentro la radice e non essere gia' visto (giri).
                real = os.path.realpath(full)
                if _inside(real_root, real) and real not in seen:
                    seen.add(real)
                    kept.append(name)
            dirs[:] = kept
            for name in sorted(files):
                if len(found) >= self.max_files or time.monotonic() - started > self.max_seconds:
                    return ScanReport(tuple(found), True, tuple(visited))
                found.append(self._entry(root, Path(current) / name, patterns, blocked))
        return ScanReport(tuple(found), False, tuple(visited))

    def _entry(
        self, root: Path, candidate: Path, patterns: tuple[str, ...], blocked: tuple[str, ...] = ()
    ) -> InventoryEntry:
        # Un collegamento a file verso i dati di Ryzhuk OS resta fuori, anche dentro la radice.
        real = os.path.realpath(candidate)
        if any(_inside(item, real) for item in blocked):
            return InventoryEntry(
                candidate.relative_to(root).as_posix(), 0, "excluded", "Ryzhuk OS data"
            )
        try:
            relative = safe_relative_path(root, candidate)
        except ProjectIntelligenceError:
            return InventoryEntry(str(candidate), 0, "excluded", "symlink escapes root")
        if self._excluded(relative, patterns):
            return InventoryEntry(relative, 0, "excluded", "ignore policy")
        if is_sensitive(relative):
            return InventoryEntry(relative, 0, "excluded", "sensitive file")
        try:
            size = candidate.stat().st_size
            if size > self.max_file_bytes:
                return InventoryEntry(relative, size, "excluded", "file exceeds size limit")
            raw = candidate.read_bytes()
        except OSError:
            return InventoryEntry(relative, 0, "excluded", "unreadable")
        if b"\x00" in raw:
            return InventoryEntry(relative, size, "excluded", "binary file")
        if _SECRET.search(raw.decode("utf-8", "replace")):
            return InventoryEntry(relative, size, "excluded", "potential secret")
        return InventoryEntry(relative, size, "included")

    def _patterns(self, root: Path) -> tuple[str, ...]:
        out = list(_DEFAULT_EXCLUSIONS)
        for name in (".gitignore", ".ryzhukignore"):
            path = root / name
            if path.is_file():
                out.extend(
                    line.strip().rstrip("/")
                    for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
                    if line.strip() and not line.startswith("#")
                )
        return tuple(out)

    @staticmethod
    def _excluded(relative: str, patterns: tuple[str, ...]) -> bool:
        parts = relative.split("/")
        return any(
            pattern in parts
            or fnmatch.fnmatch(relative, pattern)
            or fnmatch.fnmatch(parts[-1], pattern)
            for pattern in patterns
        )
