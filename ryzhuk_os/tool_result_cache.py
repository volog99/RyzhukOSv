"""Bounded deterministic cache for safe tool results.

A cache entry is valid only for the same tool arguments and source/version
identity. Callers decide which tools are safe to cache; this module never
assumes that a tool is deterministic.
"""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
import time
from typing import Any, Callable

@dataclass(frozen=True)
class ToolCacheEntry:
    key: str
    tool: str
    result: Any
    source_version: str
    created_at: float
    expires_at: float

class ToolResultCache:
    def __init__(self, *, ttl_seconds: float = 60.0, max_entries: int = 512) -> None:
        if ttl_seconds <= 0 or max_entries < 1: raise ValueError("invalid cache configuration")
        self.ttl_seconds, self.max_entries = ttl_seconds, max_entries
        self._items: dict[str, ToolCacheEntry] = {}

    @staticmethod
    def key(*, tool: str, arguments: Any, source_version: str) -> str:
        payload = json.dumps(arguments, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(f"{tool}|{source_version}|{payload}".encode("utf-8")).hexdigest()

    def get(self, key: str) -> ToolCacheEntry | None:
        item = self._items.get(key)
        if item is None or item.expires_at <= time.time():
            self._items.pop(key, None)
            return None
        return item

    def get_or_call(self, *, tool: str, arguments: Any, source_version: str,
                    producer: Callable[[], Any], ttl_seconds: float | None = None) -> tuple[Any, bool]:
        key = self.key(tool=tool, arguments=arguments, source_version=source_version)
        hit = self.get(key)
        if hit is not None:
            return hit.result, True
        result = producer()
        now = time.time()
        self._items[key] = ToolCacheEntry(
            key, tool, result, source_version, now,
            now + (ttl_seconds if ttl_seconds is not None else self.ttl_seconds),
        )
        if len(self._items) > self.max_entries:
            oldest = min(self._items.values(), key=lambda x: x.created_at)
            self._items.pop(oldest.key, None)
        return result, False

    def invalidate_source(self, source_version: str) -> int:
        keys = [k for k, v in self._items.items() if v.source_version == source_version]
        for key in keys: self._items.pop(key, None)
        return len(keys)
