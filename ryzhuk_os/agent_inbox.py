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

    def __init__(self, bus: AgentMessageBus, agent_id: str, *, copies_from=()):
        """`copies_from`: i membri della squadra di cui questo agente (il capo-squadra)
        riceve in copia i passaggi di consegne; vuoto per tutti gli altri."""
        if not agent_id.strip():
            raise ValueError("agent_id is required")
        self.bus, self.agent_id = bus, agent_id
        self.copies_from = frozenset(str(m) for m in copies_from if str(m).strip())

    def list(self, *, project_id="", task_id="", message_types=(), limit=50) -> InboxView:
        messages = self.bus.pending(
            self.agent_id,
            project_id=project_id,
            task_id=task_id,
            message_types=message_types,
            limit=limit,
        )
        return InboxView(self.agent_id, tuple(messages), len(messages))

    def copies(self, *, limit=50) -> tuple[AgentMessage, ...]:
        """I passaggi di consegne della squadra in copia: si leggono, non si accettano.

        Accettare resta del solo destinatario (`bus.pending` / `accept_handoff`): la copia
        non e' indirizzata a questo agente.
        """
        if not self.copies_from or limit < 1:
            return ()
        found = [
            message
            for message in self.bus.messages(message_types=("handoff",))
            if message.sender in self.copies_from or message.recipient in self.copies_from
        ]
        return tuple(found[-limit:])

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
