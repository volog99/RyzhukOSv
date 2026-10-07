"""Lifecycle e heartbeat degli agenti locali.

Registro in memoria, fail-closed: un agente senza heartbeat valido non può
ricevere nuovo lavoro. Non introduce un secondo database o una seconda coda.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import Enum

from .contracts.common import ContractValidationError


class AgentState(str, Enum):
    REGISTERED = "registered"
    READY = "ready"
    BUSY = "busy"
    DEGRADED = "degraded"
    OFFLINE = "offline"
    STOPPED = "stopped"


@dataclass(frozen=True)
class AgentLease:
    agent_id: str
    role: str
    state: AgentState
    registered_at: float
    heartbeat_at: float
    heartbeat_ttl: float = 30.0
    current_work_order_id: str | None = None
    health_detail: str = ""

    def __post_init__(self) -> None:
        if not self.agent_id.strip() or not self.role.strip():
            raise ContractValidationError("agent_id and role are required")
        if self.heartbeat_ttl <= 0:
            raise ContractValidationError("heartbeat_ttl must be positive")

    def alive(self, now: float) -> bool:
        return (
            self.state not in {AgentState.OFFLINE, AgentState.STOPPED}
            and now - self.heartbeat_at <= self.heartbeat_ttl
        )

    def to_dict(self, now: float | None = None) -> dict:
        moment = self.heartbeat_at if now is None else now
        return {
            "agentId": self.agent_id,
            "role": self.role,
            "state": self.state.value,
            "registeredAt": self.registered_at,
            "heartbeatAt": self.heartbeat_at,
            "heartbeatTtl": self.heartbeat_ttl,
            "alive": self.alive(moment),
            "currentWorkOrderId": self.current_work_order_id,
            "healthDetail": self.health_detail,
        }


class AgentLifecycle:
    """Registro autorevole del ciclo di vita degli agenti del processo."""

    def __init__(self, *, default_ttl: float = 30.0) -> None:
        if default_ttl <= 0:
            raise ContractValidationError("default_ttl must be positive")
        self._default_ttl = default_ttl
        self._agents: dict[str, AgentLease] = {}

    def register(
        self,
        agent_id: str,
        role: str,
        *,
        now: float,
        heartbeat_ttl: float | None = None,
    ) -> AgentLease:
        if agent_id in self._agents:
            raise ContractValidationError("agent already registered: " + agent_id)
        lease = AgentLease(
            agent_id,
            role,
            AgentState.READY,
            now,
            now,
            heartbeat_ttl or self._default_ttl,
        )
        self._agents[agent_id] = lease
        return lease

    def heartbeat(
        self, agent_id: str, *, now: float, health: str = "healthy", detail: str = ""
    ) -> AgentLease:
        agent = self._require(agent_id)
        if agent.state is AgentState.STOPPED:
            raise ContractValidationError("stopped agent cannot heartbeat")
        if health not in {"healthy", "degraded"}:
            raise ContractValidationError("health must be healthy or degraded")
        state = (
            AgentState.DEGRADED
            if health == "degraded"
            else (AgentState.BUSY if agent.current_work_order_id else AgentState.READY)
        )
        updated = replace(agent, state=state, heartbeat_at=now, health_detail=detail)
        self._agents[agent_id] = updated
        return updated

    def claim(self, agent_id: str, work_order_id: str, *, now: float) -> AgentLease:
        agent = self._require_live(agent_id, now)
        if agent.current_work_order_id is not None:
            raise ContractValidationError("agent already has work: " + agent_id)
        if agent.state is AgentState.DEGRADED:
            raise ContractValidationError("degraded agent cannot receive new work")
        updated = replace(
            agent, state=AgentState.BUSY, current_work_order_id=work_order_id
        )
        self._agents[agent_id] = updated
        return updated

    def release(self, agent_id: str, *, now: float, failed: bool = False) -> AgentLease:
        agent = self._require_live(agent_id, now)
        updated = replace(
            agent,
            state=AgentState.DEGRADED if failed else AgentState.READY,
            current_work_order_id=None,
        )
        self._agents[agent_id] = updated
        return updated

    def stop(self, agent_id: str) -> AgentLease:
        agent = self._require(agent_id)
        updated = replace(agent, state=AgentState.STOPPED, current_work_order_id=None)
        self._agents[agent_id] = updated
        return updated

    def sweep(self, *, now: float) -> tuple[str, ...]:
        expired = []
        for agent_id, agent in tuple(self._agents.items()):
            if agent.state is not AgentState.STOPPED and not agent.alive(now):
                self._agents[agent_id] = replace(
                    agent, state=AgentState.OFFLINE, current_work_order_id=None
                )
                expired.append(agent_id)
        return tuple(expired)

    def can_accept(self, agent_id: str, *, now: float) -> bool:
        try:
            agent = self._require_live(agent_id, now)
        except ContractValidationError:
            return False
        return agent.state is AgentState.READY and agent.current_work_order_id is None

    def get(self, agent_id: str) -> AgentLease:
        return self._require(agent_id)

    def list(self, *, now: float | None = None) -> tuple[dict, ...]:
        return tuple(
            a.to_dict(now)
            for a in sorted(self._agents.values(), key=lambda x: x.agent_id)
        )

    def health(self, *, now: float) -> dict:
        self.sweep(now=now)
        rows = self.list(now=now)
        counts = {state.value: 0 for state in AgentState}
        for row in rows:
            counts[row["state"]] += 1
        return {
            "status": "healthy" if not counts["offline"] else "degraded",
            "total": len(rows),
            "alive": sum(1 for row in rows if row["alive"]),
            "states": counts,
        }

    def _require(self, agent_id: str) -> AgentLease:
        try:
            return self._agents[agent_id]
        except KeyError as error:
            raise ContractValidationError("unknown agent: " + agent_id) from error

    def _require_live(self, agent_id: str, now: float) -> AgentLease:
        agent = self._require(agent_id)
        if not agent.alive(now):
            self._agents[agent_id] = replace(
                agent, state=AgentState.OFFLINE, current_work_order_id=None
            )
            raise ContractValidationError("agent heartbeat expired: " + agent_id)
        return agent


class OrchestrationState(str, Enum):
    INACTIVE = "inactive"
    ACTIVE = "active"
    PAUSED = "paused"
    BLOCKED = "blocked"
    DISABLED = "disabled"


@dataclass(frozen=True)
class OrchestrationEvent:
    agent_id: str
    old_state: OrchestrationState
    new_state: OrchestrationState
    reason: str
    at: str


class OrchestratedAgentLifecycle(AgentLifecycle):
    """Mission-level activation state layered on the existing heartbeat lease."""

    def __init__(self, *, default_ttl: float = 30.0) -> None:
        super().__init__(default_ttl=default_ttl)
        self._orchestration_states: dict[str, OrchestrationState] = {}
        self._orchestration_history: list[OrchestrationEvent] = []

    def register_orchestration(self, agent_id: str) -> None:
        self._orchestration_states.setdefault(agent_id, OrchestrationState.INACTIVE)

    def orchestration_state(self, agent_id: str) -> OrchestrationState:
        return self._orchestration_states.get(agent_id, OrchestrationState.INACTIVE)

    def transition_orchestration(
        self,
        agent_id: str,
        target: OrchestrationState,
        reason: str,
    ) -> OrchestrationEvent:
        if not reason.strip():
            raise ValueError("reason is required")
        old = self.orchestration_state(agent_id)
        if (
            old is OrchestrationState.DISABLED
            and target is not OrchestrationState.DISABLED
        ):
            raise ValueError(
                "disabled agent cannot be reactivated; create a replacement"
            )
        event = OrchestrationEvent(
            agent_id,
            old,
            target,
            reason,
            datetime.now(timezone.utc).isoformat(),
        )
        self._orchestration_states[agent_id] = target
        self._orchestration_history.append(event)
        return event

    def activate(
        self,
        agent_id: str,
        reason: str = "required by mission",
    ) -> OrchestrationEvent:
        self.register_orchestration(agent_id)
        return self.transition_orchestration(
            agent_id, OrchestrationState.ACTIVE, reason
        )

    def pause(self, agent_id: str, reason: str) -> OrchestrationEvent:
        return self.transition_orchestration(
            agent_id, OrchestrationState.PAUSED, reason
        )

    def resume(
        self,
        agent_id: str,
        reason: str = "mission resumed",
    ) -> OrchestrationEvent:
        return self.transition_orchestration(
            agent_id, OrchestrationState.ACTIVE, reason
        )

    def block(self, agent_id: str, reason: str) -> OrchestrationEvent:
        return self.transition_orchestration(
            agent_id, OrchestrationState.BLOCKED, reason
        )

    def disable(self, agent_id: str, reason: str) -> OrchestrationEvent:
        return self.transition_orchestration(
            agent_id, OrchestrationState.DISABLED, reason
        )

    def orchestration_history(self) -> tuple[OrchestrationEvent, ...]:
        return tuple(self._orchestration_history)
