"""Local semantic-ish context compression and cache.

The cache is deterministic and does not call an external model. Keys include
project/task/need/source scope so stale or cross-project context is not reused.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from time import time


@dataclass(frozen=True)
class ContextCacheEntry:
    key: str
    answer: str
    refs: tuple[str, ...]
    estimated_tokens: int
    created_at: float
    expires_at: float


class SemanticContextCache:
    def __init__(self, *, ttl_seconds: float = 300.0, max_entries: int = 1000):
        if ttl_seconds <= 0 or max_entries < 1:
            raise ValueError("invalid cache configuration")
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self._items: dict[str, ContextCacheEntry] = {}

    @staticmethod
    def key(
        *,
        project_id: str,
        task_id: str,
        need: str,
        allowed_sources: tuple[str, ...],
        detail_level: str,
    ) -> str:
        raw = "|".join(
            (
                project_id,
                task_id,
                need.strip().lower(),
                ".".join(sorted(allowed_sources)),
                detail_level,
            )
        )
        return hashlib.sha256(raw.encode()).hexdigest()

    def get(self, key: str) -> ContextCacheEntry | None:
        item = self._items.get(key)
        if item is None or item.expires_at <= time():
            self._items.pop(key, None)
            return None
        return item

    def put(
        self, key: str, answer: str, refs: tuple[str, ...], estimated_tokens: int
    ) -> ContextCacheEntry:
        now = time()
        item = ContextCacheEntry(
            key, answer, refs, estimated_tokens, now, now + self.ttl_seconds
        )
        self._items[key] = item
        if len(self._items) > self.max_entries:
            oldest = min(self._items.values(), key=lambda x: x.created_at)
            self._items.pop(oldest.key, None)
        return item


class ContextCompressor:
    """Compresses repeated/low-information lines deterministically."""

    @staticmethod
    def compress(text: str, max_tokens: int) -> str:
        if not text or max_tokens < 1:
            return ""
        seen = set()
        lines = []
        for line in text.splitlines():
            normalized = re.sub(r"\s+", " ", line).strip()
            if not normalized:
                continue
            sig = normalized.lower()
            if sig in seen:
                continue
            seen.add(sig)
            lines.append(normalized)
        out = "\n".join(lines)
        limit = max_tokens * 4
        return out if len(out) <= limit else out[:limit]

    @staticmethod
    def estimated_tokens(text: str) -> int:
        return max(1, (len(text) + 3) // 4) if text else 0
