"""Control plane applicativo per gli agenti.

Coordina lifecycle, policy, work order e message bus senza sostituire i
servizi autorevoli che gia' esistono.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AgentAdmission:
    agent_id: str
    accepted: bool
    reason: str = ""


class AgentControlPlane:
    """Punto di coordinamento prima di assegnare o accettare lavoro."""

    def __init__(self, *, lifecycle, work_orders, bus, gate=None) -> None:
        self.lifecycle = lifecycle
        self.work_orders = work_orders
        self.bus = bus
        self.gate = gate

    def admit(self, agent_id: str, *, capability: str = "") -> AgentAdmission:
        if not self.lifecycle.can_accept(agent_id):
            lease = self.lifecycle.get(agent_id)
            state = getattr(lease, "state", "unknown") if lease else "unknown"
            state = getattr(state, "value", state)
            return AgentAdmission(agent_id, False, f"agente non disponibile: {state}")
        if capability and self.gate is not None:
            lease = self.lifecycle.get(agent_id)
            state = self.gate.allows(self._agent_view(agent_id, lease), capability)
            if state == "off":
                return AgentAdmission(
                    agent_id, False, f"capability non autorizzata: {capability}"
                )
        return AgentAdmission(agent_id, True)

    def assign(self, work_order_id: str, agent_id: str, *, capability: str = "") -> Any:
        admission = self.admit(agent_id, capability=capability)
        if not admission.accepted:
            raise PermissionError(admission.reason)
        order = self.work_orders.assign(work_order_id, agent_id)
        self.lifecycle.claim(agent_id, work_order_id)
        return order

    def complete(
        self, work_order_id: str, agent_id: str, *, status: str = "completed"
    ) -> Any:
        order = self.work_orders.transition(work_order_id, status)
        self.lifecycle.release(agent_id, work_order_id)
        return order

    def reject(self, work_order_id: str, agent_id: str, reason: str) -> Any:
        order = self.work_orders.transition(work_order_id, "failed")
        self.lifecycle.release(agent_id, work_order_id)
        if self.bus is not None:
            self.bus.publish(
                "blocker",
                sender=agent_id,
                recipient="director",
                payload={"work_order_id": work_order_id, "reason": reason},
            )
        return order

    @staticmethod
    def _agent_view(agent_id: str, lease: Any) -> dict:
        return {
            "id": agent_id,
            "name": agent_id,
            "role": getattr(lease, "role", ""),
            "state": getattr(getattr(lease, "state", None), "value", ""),
        }
