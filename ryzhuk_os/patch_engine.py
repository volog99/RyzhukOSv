"""Safe, local-first patch engine for agent file changes."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PatchResult:
    status: str
    files_changed: tuple[str, ...] = ()
    insertions: int = 0
    deletions: int = 0
    reason: str = ""


class PatchEngine:
    """Validate and apply a restricted unified diff inside one workspace."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()

    def validate_paths(
        self, patch: str, allowed_paths: tuple[str, ...] = ()
    ) -> tuple[str, ...]:
        paths = tuple(dict.fromkeys(self._paths(patch)))
        allowed = set(allowed_paths)
        for path in paths:
            target = (self.root / path).resolve()
            if self.root not in target.parents and target != self.root:
                raise ValueError("patch path escapes workspace")
            if allowed and path not in allowed:
                raise PermissionError(f"path outside write scope: {path}")
        return paths

    def dry_run(self, patch: str, allowed_paths: tuple[str, ...] = ()) -> PatchResult:
        paths = self.validate_paths(patch, allowed_paths)
        if not paths:
            return PatchResult("rejected", reason="no files in patch")
        additions = sum(
            1
            for line in patch.splitlines()
            if line.startswith("+") and not line.startswith("+++")
        )
        deletions = sum(
            1
            for line in patch.splitlines()
            if line.startswith("-") and not line.startswith("---")
        )
        return PatchResult("validated", paths, additions, deletions)

    def apply(self, patch: str, allowed_paths: tuple[str, ...] = ()) -> PatchResult:
        result = self.dry_run(patch, allowed_paths)
        if result.status != "validated":
            return result
        lines = patch.splitlines()
        i = 0
        changed: list[str] = []
        while i < len(lines):
            if not lines[i].startswith("--- "):
                i += 1
                continue
            lines[i][4:].strip().split("\t", 1)[0]
            i += 1
            if i >= len(lines) or not lines[i].startswith("+++ "):
                raise ValueError("missing new-file header")
            new_raw = lines[i][4:].strip().split("\t", 1)[0]
            i += 1
            if new_raw == "/dev/null":
                raise ValueError("file deletion is not supported by this MVP")
            path = new_raw[2:] if new_raw.startswith("b/") else new_raw
            target = (self.root / path).resolve()
            if not target.exists():
                raise FileNotFoundError(path)
            original = target.read_text(encoding="utf-8").splitlines(keepends=True)
            output: list[str] = []
            cursor = 0
            while i < len(lines) and lines[i].startswith("@@"):
                m = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", lines[i])
                if not m:
                    raise ValueError("invalid unified diff hunk")
                old_start = int(m.group(1)) - 1
                i += 1
                if old_start < cursor or old_start > len(original):
                    raise ValueError("hunk position is outside target")
                output.extend(original[cursor:old_start])
                while i < len(lines) and not lines[i].startswith(("@@", "--- ")):
                    h = lines[i]
                    if h.startswith(" "):
                        h[1:] + "\n"
                        if old_start < 0:
                            raise ValueError("invalid hunk")
                        if (
                            cursor >= len(original)
                            or original[cursor].rstrip("\n") != h[1:]
                        ):
                            raise ValueError("patch context mismatch")
                        output.append(original[cursor])
                        cursor += 1
                    elif h.startswith("-"):
                        if (
                            cursor >= len(original)
                            or original[cursor].rstrip("\n") != h[1:]
                        ):
                            raise ValueError("patch deletion mismatch")
                        cursor += 1
                    elif h.startswith("+"):
                        output.append(h[1:] + "\n")
                    elif h == "\\ No newline at end of file":
                        pass
                    else:
                        raise ValueError("invalid hunk line")
                    i += 1
            output.extend(original[cursor:])
            target.write_text("".join(output), encoding="utf-8")
            changed.append(path)
        return PatchResult(
            "applied",
            tuple(dict.fromkeys(changed)),
            result.insertions,
            result.deletions,
        )

    @staticmethod
    def _paths(patch: str) -> list[str]:
        paths: list[str] = []
        for line in patch.splitlines():
            if line.startswith("+++ "):
                raw = line[4:].strip().split("\t", 1)[0]
                if raw != "/dev/null":
                    paths.append(raw[2:] if raw.startswith("b/") else raw)
            elif line.startswith("--- "):
                raw = line[4:].strip().split("\t", 1)[0]
                if raw != "/dev/null":
                    paths.append(raw[2:] if raw.startswith("a/") else raw)
        return paths
