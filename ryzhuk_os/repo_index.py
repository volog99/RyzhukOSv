"""Local repository index used by the Context Broker.

The index is deliberately deterministic and dependency-free: it records files,
basic language metadata and lightweight text search without introducing another
database. It is an in-memory view that can be rebuilt from a workspace path.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_IGNORED = frozenset(
    {".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache"}
)


@dataclass(frozen=True)
class RepoFile:
    path: str
    size: int
    language: str
    lines: int


@dataclass(frozen=True)
class RepoMatch:
    path: str
    line: int
    text: str
    score: float


class RepoIndex:
    """A rebuildable, agent-scoped index of a local repository."""

    def __init__(self, root: str | Path, ignored: set[str] | None = None):
        self.root = Path(root).resolve()
        self.ignored = DEFAULT_IGNORED | frozenset(ignored or ())
        self._files: dict[str, RepoFile] = {}
        self._contents: dict[str, str] = {}

    def build(self) -> int:
        self._files.clear()
        self._contents.clear()
        if not self.root.exists():
            raise FileNotFoundError(self.root)
        for path in sorted(self.root.rglob("*")):
            if not path.is_file() or any(part in self.ignored for part in path.parts):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            rel = path.relative_to(self.root).as_posix()
            self._contents[rel] = text
            self._files[rel] = RepoFile(
                rel,
                path.stat().st_size,
                self._language(path),
                text.count("\n") + (1 if text else 0),
            )
        return len(self._files)

    def files(self, prefix: str = "") -> tuple[RepoFile, ...]:
        return tuple(
            self._files[p] for p in sorted(self._files) if p.startswith(prefix)
        )

    def read(self, path: str) -> str | None:
        return self._contents.get(path)

    def search(self, query: str, limit: int = 20) -> list[RepoMatch]:
        terms = [
            t.lower() for t in re.findall(r"[A-Za-z0-9_./-]+", query) if len(t) >= 2
        ]
        if not terms:
            return []
        matches: list[RepoMatch] = []
        for path, content in self._contents.items():
            for number, line in enumerate(content.splitlines(), 1):
                lower = line.lower()
                hits = sum(term in lower or term in path.lower() for term in terms)
                if hits:
                    score = hits / len(terms)
                    matches.append(RepoMatch(path, number, line.strip(), score))
        matches.sort(key=lambda m: (-m.score, m.path, m.line))
        return matches[: max(0, limit)]

    @staticmethod
    def _language(path: Path) -> str:
        return {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".tsx": "typescript",
            ".jsx": "javascript",
            ".json": "json",
            ".md": "markdown",
            ".toml": "toml",
            ".yaml": "yaml",
            ".yml": "yaml",
            ".html": "html",
            ".css": "css",
            ".sql": "sql",
        }.get(path.suffix.lower(), "text")
