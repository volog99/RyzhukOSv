"""Unified memory fabric over the existing memory implementations."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from time import time
from typing import Any, Callable

LEVELS = ("working", "task", "agent", "project", "company", "long_term")


@dataclass(frozen=True)
class MemoryRecord:
    memory_id: str
    level: str
    scope_id: str
    content: str
    source: str
    provenance: tuple[str, ...] = ()
    confidence: float = 1.0
    owner: str = ""
    expires_at: float | None = None
    revision: int = 1
    tags: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.level not in LEVELS:
            raise ValueError("invalid memory level")
        if (
            not self.memory_id.strip()
            or not self.scope_id.strip()
            or not self.content.strip()
        ):
            raise ValueError("memory identity/content required")
        if not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be 0..1")

    def to_dict(self):
        return asdict(self)


class MemoryFabric:
    def __init__(self, *, audit: Callable[[dict[str, Any]], None] | None = None):
        self._items: dict[str, MemoryRecord] = {}
        self._audit = audit

    def put(self, record: MemoryRecord) -> MemoryRecord:
        self._items[record.memory_id] = record
        if self._audit:
            self._audit(
                {
                    "event": "memory.put",
                    "memoryId": record.memory_id,
                    "level": record.level,
                }
            )
        return record

    def search(
        self,
        query: str,
        *,
        scope_id: str = "",
        levels: tuple[str, ...] = (),
        limit: int = 20,
    ) -> list[MemoryRecord]:
        terms = {x.lower() for x in query.split() if x.strip()}
        now = time()
        ranked = []
        for r in self._items.values():
            if scope_id and r.scope_id != scope_id or levels and r.level not in levels:
                continue
            if r.expires_at is not None and r.expires_at <= now:
                continue
            text = (r.content + " " + " ".join(r.tags)).lower()
            hits = len([t for t in terms if t in text])
            if hits:
                ranked.append((hits * r.confidence, r))
        ranked.sort(key=lambda x: (x[0], x[1].revision), reverse=True)
        return [r for _, r in ranked[: max(1, limit)]]

    def promote(self, memory_id: str, new_level: str) -> MemoryRecord:
        if new_level not in LEVELS:
            raise ValueError("invalid memory level")
        r = self._items[memory_id]
        promoted = MemoryRecord(
            **{**asdict(r), "level": new_level, "revision": r.revision + 1}
        )
        return self.put(promoted)

    def digest(self, memory_id: str) -> str:
        return hashlib.sha256(self._items[memory_id].content.encode()).hexdigest()

    def snapshot(self) -> list[dict[str, Any]]:
        return [r.to_dict() for r in self._items.values()]
