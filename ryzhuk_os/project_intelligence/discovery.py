"""Discovery locale fail-closed: esclude prima di leggere o indicizzare."""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass
from pathlib import Path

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
_SECRET = re.compile(
    r"(?i)(?:api[_-]?key|password|secret|token)\s*[:=]\s*['\"]?[^\s'\"]{8,}"
)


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
        raise ProjectIntelligenceError(
            "PI_FORBIDDEN", "path escapes project root"
        ) from exc


class ProjectScanner:
    def __init__(self, max_file_bytes: int = 1_000_000) -> None:
        self.max_file_bytes = max_file_bytes

    def scan(self, root: Path) -> tuple[InventoryEntry, ...]:
        root = root.resolve(strict=True)
        patterns = self._patterns(root)
        found: list[InventoryEntry] = []
        for candidate in sorted(root.rglob("*")):
            if candidate.is_dir():
                continue
            try:
                relative = safe_relative_path(root, candidate)
            except ProjectIntelligenceError:
                found.append(
                    InventoryEntry(
                        str(candidate), 0, "excluded", "symlink escapes root"
                    )
                )
                continue
            if self._excluded(relative, patterns):
                found.append(InventoryEntry(relative, 0, "excluded", "ignore policy"))
                continue
            try:
                size = candidate.stat().st_size
                if size > self.max_file_bytes:
                    found.append(
                        InventoryEntry(
                            relative, size, "excluded", "file exceeds size limit"
                        )
                    )
                    continue
                raw = candidate.read_bytes()
            except OSError:
                found.append(InventoryEntry(relative, 0, "excluded", "unreadable"))
                continue
            if b"\x00" in raw:
                found.append(InventoryEntry(relative, size, "excluded", "binary file"))
            elif _SECRET.search(raw.decode("utf-8", "replace")):
                found.append(
                    InventoryEntry(relative, size, "excluded", "potential secret")
                )
            else:
                found.append(InventoryEntry(relative, size, "included"))
        return tuple(found)

    def _patterns(self, root: Path) -> tuple[str, ...]:
        out = list(_DEFAULT_EXCLUSIONS)
        for name in (".gitignore", ".ryzhukignore"):
            path = root / name
            if path.is_file():
                out.extend(
                    line.strip().rstrip("/")
                    for line in path.read_text(
                        encoding="utf-8", errors="replace"
                    ).splitlines()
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
