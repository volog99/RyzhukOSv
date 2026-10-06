"""RyzhukOS operating spine.

Single composition root for the eight architecture blocks. Existing specialized
services remain authoritative; this facade gives them a common correlation and
audit channel without creating a second policy engine.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any
from .execution_plane import ExecutionPlane
from .observability_fabric import ObservabilityFabric,TraceEvent
from .memory_fabric import MemoryFabric
from .connector_governance import ConnectorGovernance
from .connector_runtime import ConnectorRuntime
from .improvement_loop import ImprovementLoop
from .release_plane import ReleasePlane

@dataclass
class RyzhukOperatingSpine:
    production: bool = False
    observability:ObservabilityFabric
    memory:MemoryFabric
    connectors:ConnectorGovernance
    execution:ExecutionPlane
    connector_runtime:ConnectorRuntime
    improvement:ImprovementLoop
    release:ReleasePlane

    @classmethod
    def build(cls, *, production:bool=False, authorize=None, approve=None):
        obs=ObservabilityFabric()
        audit=lambda event: obs.emit(TraceEvent(
            kind="error" if "error" in str(event.get("event","")).lower() else "agent",
            correlation_id=str(event.get("correlation_id") or event.get("job",{}).get("jobId") or "system"),
            component="ryzhukos",action=str(event.get("event","event")),
            metadata=event))
        connectors=ConnectorGovernance(audit=audit)
        return cls(obs,MemoryFabric(audit=audit),connectors,
                   ExecutionPlane(authorize=authorize,audit=audit),
                   ConnectorRuntime(connectors,production=production,audit=audit),
                   ImprovementLoop(approve=approve,audit=audit),
                   ReleasePlane(audit=audit))
    def health(self)->dict[str,Any]:
        return {"status":"ok","production":self.production,
                "observability":self.observability.summary(),
                "memoryRecords":len(self.memory.snapshot()),
                "connectors":len(self.connectors.list())}
