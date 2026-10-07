"""Unified operational workspace for one agent."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .agent_inbox import AgentInbox
from .agent_message_bus import AgentMessage, AgentMessageBus
from .artifact_store import ArtifactStore
from .contracts.events import EventEnvelope
from .work_orders import WorkOrderEngine


@dataclass(frozen=True)
class AgentWorkspaceSnapshot:
    agent_id: str
    pending_messages: int
    assigned_work: tuple[str, ...]
    active_work: tuple[str, ...]
    completed_work: tuple[str, ...]
    blocked_work: tuple[str, ...]
    artifact_refs: tuple[str, ...]
    recent_decisions: tuple[str, ...]


class AgentWorkspace:
    """Thin facade over existing inbox, work-order, artifact and event systems."""

    def __init__(
        self,
        *,
        agent_id: str,
        repository: Any,
        bus: AgentMessageBus,
        artifact_store: ArtifactStore | None = None,
    ) -> None:
        if not agent_id.strip():
            raise ValueError("agent_id is required")
        self.agent_id = agent_id.strip()
        self.repository = repository
        self.bus = bus
        self.inbox = AgentInbox(bus, self.agent_id)
        self.work_orders = WorkOrderEngine(repository, bus)
        self.artifacts = artifact_store or ArtifactStore()

    def snapshot(self, *, project_id: str = "") -> AgentWorkspaceSnapshot:
        orders = self.work_orders.list(project_id=project_id)
        mine = [o for o in orders if o.assigned_agent == self.agent_id]
        events = self.repository.events() if hasattr(self.repository, "events") else []
        decisions = [
            str(e.data.get("decision", e.subject))
            for e in events
            if getattr(e, "event_type", "") == "ryzhukos.agent.decision.v1"
            and e.data.get("agentId") == self.agent_id
            and (not project_id or e.data.get("projectId") == project_id)
        ][-20:]
        artifacts = []
        for order in mine:
            artifacts.extend(order.artifact_refs)
        return AgentWorkspaceSnapshot(
            agent_id=self.agent_id,
            pending_messages=self.inbox.list(project_id=project_id).total,
            assigned_work=tuple(o.id for o in mine if o.state == "assigned"),
            active_work=tuple(o.id for o in mine if o.state == "in_progress"),
            completed_work=tuple(o.id for o in mine if o.state == "completed"),
            blocked_work=tuple(o.id for o in mine if o.state == "blocked"),
            artifact_refs=tuple(dict.fromkeys(artifacts)),
            recent_decisions=tuple(decisions),
        )

    def record_decision(
        self,
        *,
        project_id: str,
        task_id: str,
        decision: str,
        rationale: str = "",
        evidence_refs: tuple[str, ...] = (),
    ) -> str:
        if not decision.strip():
            raise ValueError("decision is required")
        if not project_id.strip() or not task_id.strip():
            raise ValueError("project_id and task_id are required")
        event = EventEnvelope.new(
            event_type="ryzhukos.agent.decision.v1",
            source="ryzhuk-os://agent-workspace",
            subject=f"agent/{self.agent_id}/decision",
            data={
                "agentId": self.agent_id,
                "projectId": project_id,
                "taskId": task_id,
                "decision": decision.strip(),
                "rationale": rationale.strip(),
                "evidenceRefs": list(evidence_refs),
            },
            correlation_id=task_id,
            causation_id=task_id,
        )
        self.repository.append_event(event)
        return event.id

    def record_artifact(
        self,
        *,
        project_id: str,
        task_id: str,
        data: bytes,
        name: str = "",
    ) -> str:
        if not project_id.strip() or not task_id.strip():
            raise ValueError("project_id and task_id are required")
        digest = self.artifacts.put(data)
        event = EventEnvelope.new(
            event_type="ryzhukos.agent.artifact.v1",
            source="ryzhuk-os://agent-workspace",
            subject=f"agent/{self.agent_id}/artifact",
            data={
                "agentId": self.agent_id,
                "projectId": project_id,
                "taskId": task_id,
                "artifactRef": digest,
                "name": name.strip(),
                "size": len(data),
            },
            correlation_id=task_id,
            causation_id=task_id,
        )
        self.repository.append_event(event)
        return digest

    def send(self, message: AgentMessage) -> str:
        if message.sender != self.agent_id:
            raise ValueError("message sender must match workspace agent_id")
        return self.bus.publish(message)

    def acknowledge(self, message_id: str, *, note: str = "") -> None:
        self.inbox.acknowledge(message_id, note=note)

    def reject(self, message_id: str, *, reason: str) -> None:
        self.inbox.reject(message_id, reason=reason)
