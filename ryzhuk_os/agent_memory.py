"""Durable, project-scoped agent memory backed by the existing event store."""

from __future__ import annotations

from dataclasses import dataclass

from .contracts.events import EventEnvelope

MEMORY_EVENT = "ryzhukos.agent.memory.v1"


@dataclass(frozen=True)
class MemoryItem:
    memory_id: str
    agent_id: str
    project_id: str
    text: str
    kind: str = "fact"
    importance: float = 1.0


class AgentMemory:
    def __init__(self, repository):
        self.repository = repository

    def remember(
        self,
        *,
        agent_id: str,
        project_id: str,
        text: str,
        kind: str = "fact",
        importance: float = 1.0,
    ) -> str:
        if not agent_id.strip() or not project_id.strip() or not text.strip():
            raise ValueError("agent_id, project_id and text are required")
        if not 0 <= importance <= 1:
            raise ValueError("importance must be between 0 and 1")
        event = EventEnvelope.new(
            event_type=MEMORY_EVENT,
            source="ryzhuk-os://agent-memory",
            subject=f"agent/{agent_id}/memory",
            data={
                "agentId": agent_id,
                "projectId": project_id,
                "text": text.strip(),
                "kind": kind.strip() or "fact",
                "importance": importance,
            },
            correlation_id=project_id,
        )
        self.repository.append_event(event)
        return event.id

    def search(
        self, *, agent_id: str, project_id: str, query: str, limit: int = 20
    ) -> list[MemoryItem]:
        terms = {t.lower() for t in query.split() if len(t) >= 2}
        result: list[tuple[float, MemoryItem]] = []
        for event in self.repository.events():
            if getattr(event, "event_type", "") != MEMORY_EVENT:
                continue
            data = getattr(event, "data", {})
            if data.get("agentId") != agent_id or data.get("projectId") != project_id:
                continue
            text = str(data.get("text", ""))
            hits = sum(t in text.lower() for t in terms)
            if hits or not terms:
                item = MemoryItem(
                    event.id,
                    agent_id,
                    project_id,
                    text,
                    str(data.get("kind", "fact")),
                    float(data.get("importance", 1.0)),
                )
                result.append((item.importance + hits * 0.1, item))
        result.sort(key=lambda x: (-x[0], x[1].memory_id))
        return [item for _, item in result[: max(0, limit)]]
