"""Bounded deterministic cache for safe tool results."""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class ToolCacheEntry:
    """One version-scoped tool result."""

    key: str
    tool: str
    result: Any
    source_version: str
    created_at: float
    expires_at: float


class ToolResultCache:
    """Cache only when the caller declares a stable source/version."""

    def __init__(self, *, ttl_seconds: float = 60.0, max_entries: int = 512) -> None:
        if ttl_seconds <= 0 or max_entries < 1:
            raise ValueError("invalid cache configuration")
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self._items: dict[str, ToolCacheEntry] = {}

    @staticmethod
    def key(
        *,
        tool: str,
        arguments: Any,
        source_version: str,
    ) -> str:
        payload = json.dumps(
            arguments,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return hashlib.sha256(
            f"{tool}|{source_version}|{payload}".encode("utf-8")
        ).hexdigest()

    def get(self, key: str) -> ToolCacheEntry | None:
        item = self._items.get(key)
        if item is None or item.expires_at <= time.time():
            self._items.pop(key, None)
            return None
        return item

    def get_or_call(
        self,
        *,
        tool: str,
        arguments: Any,
        source_version: str,
        producer: Callable[[], Any],
        ttl_seconds: float | None = None,
    ) -> tuple[Any, bool]:
        """Return a cached result or call the producer exactly once."""
        key = self.key(
            tool=tool,
            arguments=arguments,
            source_version=source_version,
        )
        hit = self.get(key)
        if hit is not None:
            return hit.result, True

        result = producer()
        now = time.time()
        ttl = ttl_seconds if ttl_seconds is not None else self.ttl_seconds
        if ttl <= 0:
            raise ValueError("ttl_seconds must be positive")
        self._items[key] = ToolCacheEntry(
            key,
            tool,
            result,
            source_version,
            now,
            now + ttl,
        )
        if len(self._items) > self.max_entries:
            oldest = min(self._items.values(), key=lambda item: item.created_at)
            self._items.pop(oldest.key, None)
        return result, False

    def invalidate_source(self, source_version: str) -> int:
        """Invalidate every entry produced from one source version."""
        keys = [
            key
            for key, item in self._items.items()
            if item.source_version == source_version
        ]
        for key in keys:
            self._items.pop(key, None)
        return len(keys)
