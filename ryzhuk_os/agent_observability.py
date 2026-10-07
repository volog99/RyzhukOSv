"""Osservabilita' coordinata degli agenti senza introdurre un secondo store."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AgentObservation:
    agent_id: str
    state: str
    alive: bool
    current_work_order_id: str | None
    role: str

    def to_dict(self) -> dict:
        return {
            "agentId": self.agent_id,
            "state": self.state,
            "alive": self.alive,
            "currentWorkOrderId": self.current_work_order_id,
            "role": self.role,
        }


class AgentObservability:
    """Vista runtime derivata da Lifecycle + Work Orders + audit esistente."""

    def __init__(self, *, lifecycle, control_center=None, ledger=None) -> None:
        self.lifecycle = lifecycle
        self.control_center = control_center
        self.ledger = ledger

    def agents(self) -> tuple[AgentObservation, ...]:
        rows = []
        for lease in self.lifecycle.list():
            state = getattr(lease.state, "value", str(lease.state))
            rows.append(
                AgentObservation(
                    agent_id=lease.agent_id,
                    state=state,
                    alive=lease.alive(),
                    current_work_order_id=lease.current_work_order_id,
                    role=lease.role,
                )
            )
        return tuple(rows)

    def summary(self, project_id: str = "") -> dict:
        agents = self.agents()
        result = {
            "agents": [item.to_dict() for item in agents],
            "counts": {
                "total": len(agents),
                "alive": sum(item.alive for item in agents),
                "busy": sum(item.state == "BUSY" for item in agents),
                "degraded": sum(item.state == "DEGRADED" for item in agents),
                "offline": sum(item.state == "OFFLINE" for item in agents),
                "stopped": sum(item.state == "STOPPED" for item in agents),
            },
        }
        if self.control_center is not None:
            result["system"] = self.control_center.health(project_id).to_dict()
        if self.ledger is not None:
            result["auditIntegrity"] = self.ledger.verify()
        return result
