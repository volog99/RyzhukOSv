"""Unified correlation view for model/tool/memory/policy/release events."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from time import time
from typing import Any

KINDS = (
    "request",
    "mission",
    "work_order",
    "agent",
    "model_call",
    "tool_call",
    "memory",
    "artifact",
    "release",
    "error",
    "security",
)


@dataclass(frozen=True)
class TraceEvent:
    kind: str
    correlation_id: str
    component: str
    action: str
    status: str = "ok"
    risk_level: str = "low"
    timestamp: float = field(default_factory=time)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError("invalid observability kind")
        if not self.correlation_id.strip():
            raise ValueError("correlation_id required")


class ObservabilityFabric:
    def __init__(self, max_events: int = 5000):
        self.max_events = max(1, max_events)
        self._events: list[Any] = []

    def emit(self, event: TraceEvent) -> None:
        self._events.append(event)
        if len(self._events) > self.max_events:
            del self._events[: len(self._events) - self.max_events]

    def trace(self, correlation_id: str) -> list[TraceEvent]:
        return [e for e in self._events if e.correlation_id == correlation_id]

    def summary(self) -> dict[str, Any]:
        by_kind = {k: 0 for k in KINDS}
        failures = 0
        for e in self._events:
            by_kind[e.kind] = by_kind.get(e.kind, 0) + 1
            failures += e.status not in {"ok", "success", "completed"}
        return {"events": len(self._events), "byKind": by_kind, "failures": failures}

    def export(self) -> list[dict[str, Any]]:
        return [asdict(e) for e in self._events]
