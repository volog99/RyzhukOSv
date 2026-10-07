"""RyzhukOS operating spine.

Single composition root for the eight architecture blocks. Existing specialized
services remain authoritative; this facade gives them a common correlation and
audit channel without creating a second policy engine.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .connector_governance import ConnectorGovernance
from .connector_runtime import ConnectorRuntime
from .execution_plane import ExecutionPlane
from .improvement_loop import ImprovementLoop
from .memory_fabric import MemoryFabric
from .observability_fabric import ObservabilityFabric, TraceEvent
from .release_plane import ReleasePlane


@dataclass
class RyzhukOperatingSpine:
    observability: ObservabilityFabric
    memory: MemoryFabric
    connectors: ConnectorGovernance
    execution: ExecutionPlane
    connector_runtime: ConnectorRuntime
    improvement: ImprovementLoop
    release: ReleasePlane
    production: bool = False

    @classmethod
    def build(
        cls,
        *,
        production: bool = False,
        authorize=None,
        approve=None,
        memory_writer=None,
        evaluator=None,
    ):
        obs = ObservabilityFabric()

        def audit(event):
            return obs.emit(
                TraceEvent(
                    kind=(
                        "error"
                        if "error" in str(event.get("event", "")).lower()
                        else "agent"
                    ),
                    correlation_id=str(
                        event.get("correlation_id")
                        or event.get("job", {}).get("jobId")
                        or "system"
                    ),
                    component="ryzhukos",
                    action=str(event.get("event", "event")),
                    metadata=event,
                )
            )

        connectors = ConnectorGovernance(audit=audit)
        memory_fabric = MemoryFabric(audit=audit)
        return cls(
            observability=obs,
            memory=memory_fabric,
            connectors=connectors,
            execution=ExecutionPlane(authorize=authorize, audit=audit),
            connector_runtime=ConnectorRuntime(
                connectors, production=production, audit=audit
            ),
            improvement=ImprovementLoop(approve=approve, audit=audit),
            release=ReleasePlane(audit=audit),
            production=production,
        )

    def health(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "production": self.production,
            "observability": self.observability.summary(),
            "memoryRecords": len(self.memory.snapshot()),
            "connectors": len(self.connectors.list()),
        }
