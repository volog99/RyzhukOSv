"""Task-scoped capability grants built on the existing policy Gate."""
from __future__ import annotations
import time, uuid
from typing import Callable
from agenthub.contracts.control_plane import AccessGrant, AgentIdentity, CapabilityAction, CapabilityRequest

class CapabilityDenied(PermissionError):
    """The requested capability is not currently usable."""

class CapabilityManager:
    def __init__(self, gate, *, clock: Callable[[], float] = time.time) -> None:
        self.gate = gate
        self.clock = clock
        self._grants: dict[str, AccessGrant] = {}

    def request(self, *, agent: AgentIdentity, resource_ref: str, capability: str,
                action: CapabilityAction, task_id: str, ttl_seconds: int = 300,
                detail: str = "") -> CapabilityRequest:
        if not resource_ref.strip() or not task_id.strip():
            raise ValueError("resource_ref and task_id are required")
        if ttl_seconds < 1:
            raise ValueError("ttl_seconds must be positive")
        return CapabilityRequest(
            id="cap_" + uuid.uuid4().hex, agent_id=agent.id,
            resource_ref=resource_ref, capability=capability, action=action,
            task_id=task_id, requested_ttl_seconds=ttl_seconds, detail=detail[:600],
        )

    def grant(self, request: CapabilityRequest, *, agent: dict,
              ttl_seconds: int | None = None) -> AccessGrant:
        if request.agent_id != str(agent.get("id") or ""):
            raise CapabilityDenied("capability request does not belong to this agent")
        self.gate.check(agent, request.capability, request.detail)
        ttl = request.requested_ttl_seconds if ttl_seconds is None else ttl_seconds
        if ttl < 1 or ttl > request.requested_ttl_seconds:
            raise CapabilityDenied("grant TTL exceeds the requested scope")
        grant = AccessGrant(
            id="grant_" + uuid.uuid4().hex, request_id=request.id,
            agent_id=request.agent_id, task_id=request.task_id,
            resource_ref=request.resource_ref, capability=request.capability,
            action=request.action, expires_at=self.clock() + ttl, secretless=True,
        )
        self._grants[grant.id] = grant
        return grant

    def check(self, grant_id: str, *, agent_id: str, task_id: str) -> AccessGrant:
        grant = self._grants.get(grant_id)
        if grant is None:
            raise CapabilityDenied("unknown capability grant")
        if grant.agent_id != agent_id or grant.task_id != task_id:
            raise CapabilityDenied("grant scope does not match agent/task")
        if grant.expires_at <= self.clock():
            raise CapabilityDenied("capability grant expired")
        return grant

    def revoke(self, grant_id: str) -> None:
        self._grants.pop(grant_id, None)

    def active(self, *, agent_id: str = "", task_id: str = "") -> tuple[AccessGrant, ...]:
        now = self.clock()
        return tuple(g for g in self._grants.values()
                     if g.expires_at > now
                     and (not agent_id or g.agent_id == agent_id)
                     and (not task_id or g.task_id == task_id))
