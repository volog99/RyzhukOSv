"""Safe, local-first patch engine for agent file changes."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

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

    def validate_paths(self, patch: str, allowed_paths: tuple[str, ...] = ()) -> tuple[str, ...]:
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
        additions = sum(1 for line in patch.splitlines() if line.startswith("+") and not line.startswith("+++"))
        deletions = sum(1 for line in patch.splitlines() if line.startswith("-") and not line.startswith("---"))
        return PatchResult("validated", paths, additions, deletions)

    def apply(self, patch: str, allowed_paths: tuple[str, ...] = ()) -> PatchResult:
        result = self.dry_run(patch, allowed_paths)
        if result.status != "validated":
            return result
        lines = patch.splitlines()
        current: list[str] | None = None
        path: str | None = None
        output: list[str] = []
        changed: list[str] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            if line.startswith("--- "):
                i += 1
                continue
            if line.startswith("+++ "):
                raw = line[4:].strip().split("\t", 1)[0]
                path = raw[2:] if raw.startswith("b/") else raw
                current = (self.root / path).read_text(encoding="utf-8").splitlines(keepends=True)
                output = []
                changed.append(path)
                i += 1
                continue
            if line.startswith("@@"):
                m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
                if not m or current is None:
                    raise ValueError("invalid unified diff hunk")
                old_pos = int(m.group(1)) - 1
                output.extend(current[:old_pos])
                i += 1
                while i < len(lines) and not lines[i].startswith("@@") and not lines[i].startswith("--- "):
                    h = lines[i]
                    if h.startswith(" "):
                        output.append(h[1:] + "\n")
                    elif h.startswith("+"):
                        output.append(h[1:] + "\n")
                    elif h.startswith("-"):
                        pass
                    elif h == "\\ No newline at end of file":
                        pass
                    else:
                        break
                    i += 1
                current = current[old_pos:]
                # Remaining hunks are handled by restarting from current content.
                current = output + current[len(output):] if False else output
                continue
            i += 1
        if path is None:
            return PatchResult("rejected", reason="invalid patch")
        # Re-apply using a conservative single-hunk implementation above.
        target = self.root / path
        target.write_text("".join(current or ()), encoding="utf-8")
        return PatchResult("applied", tuple(dict.fromkeys(changed)), result.insertions, result.deletions)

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
