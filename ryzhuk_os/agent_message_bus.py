"""Bus interno per la comunicazione strutturata tra agenti.

Il bus usa gli EventEnvelope gia' presenti in Ryzhuk OS come registro durevole:
non crea un secondo database o un secondo formato di eventi. La chat resta una
superficie di visualizzazione; il bus e' il canale operativo.

La consegna e' at-least-once: un messaggio resta pendente finche' il destinatario
non emette un ack/reject. Gli ack sono eventi separati e quindi auditabili.
"""

from __future__ import annotations

import uuid
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Protocol

from .contracts.events import EventEnvelope

MESSAGE_TYPES = (
    "intent_route",
    "task_assignment",
    "context_request",
    "context_answer",
    "handoff",
    "artifact_created",
    "patch_proposal",
    "review_request",
    "review_result",
    "blocker",
    "decision_record",
    "cost_warning",
)

PRIORITIES = ("low", "normal", "high", "urgent")
MESSAGE_EVENT = "rz.agent.message"
ACK_EVENT = "rz.agent.message.ack"
REJECT_EVENT = "rz.agent.message.reject"
ACCEPT_HANDOFF_EVENT = "rz.agent.message.handoff.accepted"


class MessageBusError(ValueError):
    """Errore di validazione del contratto del bus."""


class EventRepository(Protocol):
    def append_event(self, event: Any) -> None: ...

    def events(self, correlation_id: str = "") -> list[Any]: ...


@dataclass(frozen=True)
class AgentMessage:
    """Messaggio operativo piccolo, tipizzato e referenziale."""

    type: str
    sender: str
    recipient: str
    summary: str
    project_id: str = ""
    task_id: str = ""
    artifact_refs: tuple[str, ...] = ()
    context_refs: tuple[str, ...] = ()
    requested_action: str = ""
    max_context_tokens: int = 0
    priority: str = "normal"
    requires_ack: bool = True
    message_id: str = field(default_factory=lambda: "msg_" + uuid.uuid4().hex)
    correlation_id: str = ""
    causation_id: str = ""
    objective: str = ""
    open_questions: tuple[str, ...] = ()
    work_order_revision: int = 0

    def __post_init__(self) -> None:
        if self.type not in MESSAGE_TYPES:
            raise MessageBusError("unknown message type: " + self.type)
        for name, value in (
            ("sender", self.sender),
            ("recipient", self.recipient),
            ("summary", self.summary),
        ):
            if not value.strip():
                raise MessageBusError(f"{name} is required")
        if self.priority not in PRIORITIES:
            raise MessageBusError("unknown priority: " + self.priority)
        if self.max_context_tokens < 0:
            raise MessageBusError("max_context_tokens cannot be negative")
        if not self.project_id and not self.task_id:
            raise MessageBusError("project_id or task_id is required")

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["artifact_refs"] = list(self.artifact_refs)
        payload["context_refs"] = list(self.context_refs)
        if not payload["objective"]:
            payload.pop("objective")
        if self.open_questions:
            payload["open_questions"] = list(self.open_questions)
        else:
            payload.pop("open_questions")
        if not self.work_order_revision:
            payload.pop("work_order_revision")
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AgentMessage":
        return cls(
            type=str(data.get("type", "")),
            sender=str(data.get("sender", "")),
            recipient=str(data.get("recipient", "")),
            summary=str(data.get("summary", "")),
            project_id=str(data.get("project_id", "")),
            task_id=str(data.get("task_id", "")),
            artifact_refs=tuple(str(x) for x in data.get("artifact_refs", ())),
            context_refs=tuple(str(x) for x in data.get("context_refs", ())),
            requested_action=str(data.get("requested_action", "")),
            max_context_tokens=int(data.get("max_context_tokens", 0)),
            priority=str(data.get("priority", "normal")),
            requires_ack=bool(data.get("requires_ack", True)),
            message_id=str(data.get("message_id", "")),
            correlation_id=str(data.get("correlation_id", "")),
            causation_id=str(data.get("causation_id", "")),
            objective=str(data.get("objective", "")),
            work_order_revision=int(data.get("work_order_revision", 0)),
            open_questions=tuple(str(x) for x in data.get("open_questions", ())),
        )


class AgentMessageBus:
    """Message bus durevole costruito sul ContractRepository esistente.

    Il bus non esegue direttamente il lavoro degli agenti. Pubblica contratti,
    permette il polling e registra gli esiti di consegna. L'orchestratore e i
    daemon degli agenti possono quindi essere aggiunti sopra questa API.
    """

    def __init__(
        self,
        repository: EventRepository,
        *,
        source: str = "ryzhuk-os://agent-message-bus",
    ) -> None:
        self.repository = repository
        self.source = source
        self._subscribers: list[Callable[[AgentMessage], None]] = []

    def subscribe(self, callback: Callable[[AgentMessage], None]) -> Callable[[], None]:
        """Registra un listener locale e restituisce una funzione di unsubscribe."""
        self._subscribers.append(callback)

        def unsubscribe() -> None:
            try:
                self._subscribers.remove(callback)
            except ValueError:
                pass

        return unsubscribe

    def publish(self, message: AgentMessage, *, operator_id: str = "") -> str:
        """Pubblica un messaggio e restituisce il suo id."""
        self.repository.append_event(self.message_event(message, operator_id=operator_id))
        self.notify(message)
        return message.message_id

    def message_event(self, message: AgentMessage, *, operator_id: str = "") -> EventEnvelope:
        return EventEnvelope.new(
            MESSAGE_EVENT,
            self.source,
            f"agent:{message.recipient}",
            message.to_dict(),
            correlation_id=message.correlation_id or message.message_id,
            causation_id=message.causation_id,
            actor_type="owner" if operator_id else "ai",
            actor_id=operator_id or message.sender,
            visibility="ai",
            risk="low",
            project=message.project_id,
        )

    def notify(self, message: AgentMessage) -> None:
        # I subscriber sono best-effort: un listener UI non deve annullare la
        # persistenza del messaggio.
        for callback in tuple(self._subscribers):
            try:
                callback(message)
            except Exception:
                continue

    def pending(
        self,
        recipient: str,
        *,
        message_types: tuple[str, ...] = (),
        project_id: str = "",
        task_id: str = "",
        limit: int = 50,
    ) -> list[AgentMessage]:
        """Restituisce messaggi non ancora ack/reject dal destinatario."""
        if limit < 1:
            raise MessageBusError("limit must be positive")

        acked = self._terminal_ids()
        result: list[AgentMessage] = []
        events = self.repository.events()
        for event in events:
            if getattr(event, "event_type", "") != MESSAGE_EVENT:
                continue
            try:
                message = AgentMessage.from_dict(dict(getattr(event, "data", {})))
            except (TypeError, ValueError, MessageBusError):
                continue
            if message.message_id in acked:
                continue
            if message.recipient not in {recipient, "*"}:
                continue
            if message_types and message.type not in message_types:
                continue
            if project_id and message.project_id != project_id:
                continue
            if task_id and message.task_id != task_id:
                continue
            result.append(message)
            if len(result) >= limit:
                break
        return result

    def ack(self, message_id: str, recipient: str, *, note: str = "") -> None:
        """Conferma la consegna/lettura di un messaggio."""
        self._terminal(message_id, recipient, ACK_EVENT, note)

    def reject(
        self, message_id: str, recipient: str, *, reason: str, operator_id: str = ""
    ) -> None:
        """Rifiuta un messaggio con una motivazione auditabile."""
        if not reason.strip():
            raise MessageBusError("reject reason is required")
        self._terminal(message_id, recipient, REJECT_EVENT, reason, operator_id=operator_id)

    def status(self, message_id: str) -> str:
        """Restituisce pending, acknowledged, accepted o rejected."""
        outcomes = {
            event.event_type
            for event in self.repository.events(message_id)
            if getattr(event, "correlation_id", "") == message_id
        }
        if ACCEPT_HANDOFF_EVENT in outcomes:
            return "accepted"
        if REJECT_EVENT in outcomes:
            return "rejected"
        if ACK_EVENT in outcomes:
            return "acknowledged"
        return "pending"

    def _terminal_ids(self) -> set[str]:
        ids: set[str] = set()
        for event in self.repository.events():
            event_type = getattr(event, "event_type", "")
            if event_type not in {ACK_EVENT, REJECT_EVENT, ACCEPT_HANDOFF_EVENT}:
                continue
            correlation_id = str(getattr(event, "correlation_id", ""))
            if correlation_id:
                ids.add(correlation_id)
        return ids

    def handoffs_for(self, task_id: str) -> list[AgentMessage]:
        return [m for m in self._messages(task_id) if m.type == "handoff" and m.task_id == task_id]

    def _messages(self, correlation_id: str = ""):
        for event in self.repository.events(correlation_id):
            if getattr(event, "event_type", "") != MESSAGE_EVENT:
                continue
            try:
                message = AgentMessage.from_dict(dict(getattr(event, "data", {})))
            except (TypeError, ValueError, MessageBusError):
                continue
            yield message

    def messages(self, *, message_types: tuple[str, ...] = ()) -> list[AgentMessage]:
        """Tutti i messaggi del registro, in ordine; vista in sola lettura (copie, S14a)."""
        return [m for m in self._messages() if not message_types or m.type in message_types]

    def message(self, message_id: str) -> AgentMessage | None:
        return next((m for m in self._messages() if m.message_id == message_id), None)

    def _terminal(
        self,
        message_id: str,
        recipient: str,
        event_type: str,
        note: str,
        *,
        operator_id: str = "",
    ) -> None:
        if not message_id.strip() or not recipient.strip():
            raise MessageBusError("message_id and recipient are required")
        transaction = getattr(self.repository, "transaction", nullcontext)
        with transaction():
            status = self.status(message_id)
            message = self.message(message_id)
            if message is None:
                raise MessageBusError("message not found")
            if message.recipient not in {recipient, "*"}:
                raise MessageBusError("recipient is not authorized for this message")
            followup_rejection = (
                message.type == "handoff"
                and status == "acknowledged"
                and event_type == REJECT_EVENT
            )
            if status != "pending" and not followup_rejection:
                raise MessageBusError("message is already terminal")
            self.repository.append_event(
                self.outcome_event(message_id, recipient, event_type, note, operator_id=operator_id)
            )

    def outcome_event(
        self,
        message_id: str,
        recipient: str,
        event_type: str,
        note: str = "",
        *,
        operator_id: str = "",
    ) -> EventEnvelope:
        return EventEnvelope.new(
            event_type,
            self.source,
            f"agent:{recipient}",
            {"message_id": message_id, "recipient": recipient, "note": note},
            correlation_id=message_id,
            causation_id=message_id,
            actor_type="owner" if operator_id else "ai",
            actor_id=operator_id or recipient,
            visibility="ai",
            risk="low",
        )
