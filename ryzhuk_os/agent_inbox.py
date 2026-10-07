"""Per-agent operational inbox built on the existing AgentMessageBus."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .agent_message_bus import AgentMessage, AgentMessageBus


@dataclass(frozen=True)
class InboxView:
    agent_id: str
    messages: tuple[AgentMessage, ...]
    total: int


class AgentInbox:
    """Thin agent-scoped facade; persistence remains exclusively in the bus."""

    def __init__(self, bus: AgentMessageBus, agent_id: str):
        if not agent_id.strip():
            raise ValueError("agent_id is required")
        self.bus, self.agent_id = bus, agent_id

    def list(
        self, *, project_id="", task_id="", message_types=(), limit=50
    ) -> InboxView:
        messages = self.bus.pending(
            self.agent_id,
            project_id=project_id,
            task_id=task_id,
            message_types=message_types,
            limit=limit,
        )
        return InboxView(self.agent_id, tuple(messages), len(messages))

    def get(self, message_id: str) -> AgentMessage:
        for message in self.bus.pending(self.agent_id, limit=1000):
            if message.message_id == message_id:
                return message
        raise KeyError(message_id)

    def acknowledge(self, message_id: str, *, note="") -> None:
        self.bus.ack(message_id, self.agent_id, note=note)

    def reject(self, message_id: str, *, reason: str) -> None:
        self.bus.reject(message_id, self.agent_id, reason=reason)

    def subscribe(self, callback: Any):
        def on_message(message: AgentMessage) -> None:
            if message.recipient in {self.agent_id, "*"}:
                callback(message)

        return self.bus.subscribe(on_message)
