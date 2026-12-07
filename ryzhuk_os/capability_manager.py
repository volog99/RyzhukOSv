"""Task-scoped capability grants built on the existing policy Gate."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Callable

from ryzhuk_os.contracts.control_plane import (
    AccessGrant,
    AgentIdentity,
    CapabilityAction,
    CapabilityRequest,
)


class CapabilityDenied(PermissionError):
    """The requested capability is not currently usable."""


class CapabilityManager:
    def __init__(self, gate, *, clock: Callable[[], float] = time.time) -> None:
        self.gate = gate
        self.clock = clock
        self._grants: dict[str, AccessGrant] = {}
        self._tasks: dict[str, str] = {}

    def _expiry(self, seconds: int) -> str:
        return datetime.fromtimestamp(self.clock() + seconds, timezone.utc).isoformat()

    def request(
        self,
        *,
        agent: AgentIdentity,
        resource_id: str,
        capability: str,
        action: CapabilityAction,
        task_id: str,
        ttl_seconds: int = 300,
        detail: str = "",
    ) -> CapabilityRequest:
        if not resource_id.strip() or not task_id.strip():
            raise ValueError("resource_id and task_id are required")
        if ttl_seconds < 1:
            raise ValueError("ttl_seconds must be positive")
        project_id = agent.project_id
        if not project_id.strip():
            raise ValueError("agent project_id is required")
        return CapabilityRequest(
            request_id="cap_" + uuid.uuid4().hex,
            agent_id=agent.agent_id,
            project_id=project_id,
            task_id=task_id,
            capability=capability,
            action=action,
            resource_id=resource_id,
            reason=detail[:600],
            duration_seconds=ttl_seconds,
        )

    def grant(
        self, request: CapabilityRequest, *, agent: dict, ttl_seconds: int | None = None
    ) -> AccessGrant:
        if request.agent_id != str(agent.get("id") or ""):
            raise CapabilityDenied("capability request does not belong to this agent")
        self.gate.check(agent, request.capability, request.reason)
        ttl = request.duration_seconds if ttl_seconds is None else ttl_seconds
        if ttl < 1 or ttl > request.duration_seconds:
            raise CapabilityDenied("grant TTL exceeds the requested scope")
        grant = AccessGrant(
            grant_id="grant_" + uuid.uuid4().hex,
            request_id=request.request_id,
            agent_id=request.agent_id,
            resource_id=request.resource_id,
            capability=request.capability,
            action=request.action,
            expires_at=self._expiry(ttl),
            secretless=True,
            constraints=(f"project:{request.project_id}", f"task:{request.task_id}"),
        )
        self._grants[grant.grant_id] = grant
        self._tasks[grant.grant_id] = request.task_id
        return grant

    def check(self, grant_id: str, *, agent_id: str, task_id: str) -> AccessGrant:
        grant = self._grants.get(grant_id)
        if grant is None:
            raise CapabilityDenied("unknown capability grant")
        if grant.agent_id != agent_id or self._tasks.get(grant_id) != task_id:
            raise CapabilityDenied("grant scope does not match agent/task")
        expiry = datetime.fromisoformat(grant.expires_at).timestamp()
        if expiry <= self.clock():
            raise CapabilityDenied("capability grant expired")
        return grant

    def revoke(self, grant_id: str) -> None:
        self._grants.pop(grant_id, None)
        self._tasks.pop(grant_id, None)

    def active(self, *, agent_id: str = "", task_id: str = "") -> tuple[AccessGrant, ...]:
        out = []
        for grant in self._grants.values():
            if agent_id and grant.agent_id != agent_id:
                continue
            if task_id and self._tasks.get(grant.grant_id) != task_id:
                continue
            try:
                if datetime.fromisoformat(grant.expires_at).timestamp() > self.clock():
                    out.append(grant)
            except ValueError:
                continue
        return tuple(out)
