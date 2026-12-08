"""Canonical work orders for multi-agent execution.

Work orders are the durable unit of work above the legacy/UI task queue.
They are stored through ContractRepository and communicate through AgentMessageBus.
"""

from __future__ import annotations

import hmac
import uuid
from dataclasses import dataclass, replace
from math import isfinite

from .agent_message_bus import ACCEPT_HANDOFF_EVENT, AgentMessage, AgentMessageBus
from .contract_store import ContractRepository
from .contracts.codec import register_contract
from .contracts.common import ContractConflict, ContractValidationError
from .contracts.events import EventEnvelope
from .contracts.work_order import DataClassification

WORK_ORDER_STATES = (
    "draft",
    "ready",
    "assigned",
    "in_progress",
    "blocked",
    "completed",
    "failed",
    "cancelled",
)
TERMINAL_STATES = {"completed", "failed", "cancelled"}


@dataclass(frozen=True)
class WorkOrder:
    id: str
    title: str
    objective: str
    project_id: str
    parent_id: str = ""
    dependencies: tuple[str, ...] = ()
    assigned_agent: str = ""
    acceptance_criteria: tuple[str, ...] = ()
    artifact_refs: tuple[str, ...] = ()
    priority: str = "normal"
    max_context_tokens: int = 0
    # 0 means no paid budget: only free models are routed (CostMode.ZERO_BUDGET).
    # The cap covers this order and every continuation below it (parent_id chain).
    budget_usd: float = 0.0
    state: str = "draft"
    correlation_id: str = ""
    revision: int = 0
    updated_at: str = ""
    data_classification: DataClassification = DataClassification.INTERNAL

    CONTRACT_TYPE = "execution-work-order"

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.title.strip() or not self.objective.strip():
            raise ContractValidationError("work order id, title and objective are required")
        if not self.project_id.strip():
            raise ContractValidationError("project_id is required")
        if self.state not in WORK_ORDER_STATES:
            raise ContractValidationError("unknown work order state: " + self.state)
        if self.priority not in ("low", "normal", "high", "urgent"):
            raise ContractValidationError("unknown priority: " + self.priority)
        if self.max_context_tokens < 0 or not isfinite(self.budget_usd) or self.budget_usd < 0:
            raise ContractValidationError("invalid context or cost budget")
        if not isinstance(self.data_classification, DataClassification):
            raise ContractValidationError("invalid data classification")

    @property
    def schema_version(self) -> str:
        return "1.0"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "objective": self.objective,
            "projectId": self.project_id,
            "parentId": self.parent_id,
            "dependencies": list(self.dependencies),
            "assignedAgent": self.assigned_agent,
            "acceptanceCriteria": list(self.acceptance_criteria),
            "artifactRefs": list(self.artifact_refs),
            "priority": self.priority,
            "maxContextTokens": self.max_context_tokens,
            "budgetUsd": self.budget_usd,
            "dataClassification": self.data_classification.value,
            "state": self.state,
            "correlationId": self.correlation_id,
            "revision": self.revision,
            "updatedAt": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "WorkOrder":
        return cls(
            id=str(data.get("id", "")),
            title=str(data.get("title", "")),
            objective=str(data.get("objective", "")),
            project_id=str(data.get("projectId", "")),
            parent_id=str(data.get("parentId", "")),
            dependencies=tuple(data.get("dependencies", ())),
            assigned_agent=str(data.get("assignedAgent", "")),
            acceptance_criteria=tuple(data.get("acceptanceCriteria", ())),
            artifact_refs=tuple(data.get("artifactRefs", ())),
            priority=str(data.get("priority", "normal")),
            max_context_tokens=int(data.get("maxContextTokens", 0)),
            budget_usd=float(data.get("budgetUsd", 0.0)),
            data_classification=DataClassification(data.get("dataClassification", "internal")),
            state=str(data.get("state", "draft")),
            correlation_id=str(data.get("correlationId", "")),
            revision=int(data.get("revision", 0)),
            updated_at=str(data.get("updatedAt", "")),
        )


register_contract(WorkOrder.CONTRACT_TYPE, "1.0", WorkOrder)


class WorkOrderError(ValueError):
    pass


class WorkOrderClaimError(WorkOrderError):
    """The proposed worker no longer owns the same runnable revision."""


_CREATION_RECEIPT = "ryzhukos.execution-work-order.creation-receipt.v1"


class WorkOrderSubmissionConflict(WorkOrderError):
    """The same submission was already used for a different order."""


@dataclass(frozen=True)
class WorkOrderSubmission:
    order_id: str
    operator_id: str
    fingerprint: str


class WorkOrderEngine:
    """Creates, assigns and advances durable work orders.

    Dependency checks happen before assignment. Every assignment is emitted as
    a typed message, so an agent can work from its inbox without joining a
    common chat room.
    """

    def __init__(self, repository: ContractRepository, bus: AgentMessageBus):
        self.repository = repository
        self.bus = bus

    def create(
        self,
        *,
        project_id: str,
        title: str,
        objective: str,
        parent_id: str = "",
        dependencies: tuple[str, ...] = (),
        acceptance_criteria: tuple[str, ...] = (),
        priority: str = "normal",
        max_context_tokens: int = 0,
        budget_usd: float = 0.0,
        assigned_agent: str = "",
        data_classification: DataClassification = DataClassification.INTERNAL,
        submission: WorkOrderSubmission | None = None,
    ) -> WorkOrder:
        order = WorkOrder(
            id=submission.order_id if submission else "wo_" + uuid.uuid4().hex,
            title=title.strip(),
            objective=objective.strip(),
            project_id=project_id.strip(),
            parent_id=parent_id,
            dependencies=tuple(dict.fromkeys(dependencies)),
            acceptance_criteria=tuple(x.strip() for x in acceptance_criteria if x.strip()),
            priority=priority,
            max_context_tokens=max_context_tokens,
            budget_usd=budget_usd,
            data_classification=data_classification,
            assigned_agent=assigned_agent,
            state="ready",
        )
        notice = None
        with self.repository.transaction():
            if submission:
                existing = self.repository.get(WorkOrder.CONTRACT_TYPE, order.id)
                if existing is not None:
                    if existing.project_id == order.project_id and any(
                        event.event_type == _CREATION_RECEIPT
                        and event.actor_id == submission.operator_id
                        and hmac.compare_digest(
                            str(event.data.get("fingerprint", "")), submission.fingerprint
                        )
                        for event in self.repository.events(order.id)
                    ):
                        return existing
                    raise WorkOrderSubmissionConflict("L’invio è già legato a un altro incarico.")
            self.repository.save(order, expected_revision=0)
            persisted = self.get(order.id)
            if assigned_agent:
                persisted, notice = self._record_assignment(persisted, assigned_agent)
            if submission:
                self.repository.append_event(
                    EventEnvelope.new(
                        _CREATION_RECEIPT,
                        "ryzhukos://work-orders",
                        order.id,
                        {"fingerprint": submission.fingerprint},
                        order.id,
                        actor_type="owner",
                        actor_id=submission.operator_id,
                        visibility="owner",
                        project=order.project_id,
                    )
                )
        if notice is not None:
            self.bus.notify(notice)
        return persisted

    def get(self, work_order_id: str) -> WorkOrder:
        order = self.repository.get(WorkOrder.CONTRACT_TYPE, work_order_id)
        if order is None:
            raise WorkOrderError("work order not found: " + work_order_id)
        return order

    def list(self, project_id: str = "", state: str = "") -> list[WorkOrder]:
        if state and state not in WORK_ORDER_STATES:
            raise WorkOrderError("unknown work order state: " + state)
        return self.repository.list(WorkOrder.CONTRACT_TYPE, project_id, state)

    def assign(self, work_order_id: str, agent_id: str) -> WorkOrder:
        with self.repository.transaction():
            updated, notice = self._record_assignment(self.get(work_order_id), agent_id)
        self.bus.notify(notice)
        return updated

    def _record_assignment(
        self,
        order: WorkOrder,
        agent_id: str,
    ) -> tuple[WorkOrder, AgentMessage]:
        """Store the order and inbox event in the caller's one transaction."""
        if self.bus.repository is not self.repository:
            raise WorkOrderError("assignment requires a shared contract repository")
        if order.state not in {"ready", "assigned"}:
            raise WorkOrderError("only ready/assigned work orders can be assigned")
        recipient = agent_id.strip()
        if not recipient:
            raise WorkOrderError("agent_id is required")
        self._assert_dependencies_complete(order)
        updated = replace(order, assigned_agent=recipient, state="assigned")
        self.repository.save(updated, expected_revision=order.revision)
        notice = AgentMessage(
            type="task_assignment",
            sender="ryzhuk-os",
            recipient=recipient,
            summary=order.title,
            project_id=order.project_id,
            task_id=order.id,
            artifact_refs=order.artifact_refs,
            requested_action=order.objective,
            max_context_tokens=order.max_context_tokens,
            priority=order.priority,
            correlation_id=order.correlation_id or order.id,
        )
        self.repository.append_event(self.bus.message_event(notice))
        return self.get(order.id), notice

    def accept_handoff(
        self, message_id: str, recipient: str, *, operator_id: str = ""
    ) -> WorkOrder:
        """Accept a transfer for a not-yet-started order; never grants new permissions."""
        if self.bus.repository is not self.repository:
            raise WorkOrderError("handoff requires a shared contract repository")
        with self.repository.transaction():
            message = self.bus.message(message_id)
            if message is None or message.type != "handoff":
                raise WorkOrderError("handoff not found")
            if message.recipient != recipient or recipient == "*":
                raise WorkOrderError("recipient is not authorized for this handoff")
            order = self.get(message.task_id)
            state = self.bus.status(message_id)
            if state == "accepted":
                if order.assigned_agent != recipient:
                    raise WorkOrderError("handoff was accepted but assignment has changed")
                return order
            if state not in {"pending", "acknowledged"}:
                raise WorkOrderError("handoff has already been rejected")
            if not message.work_order_revision or order.revision != message.work_order_revision:
                raise WorkOrderError("handoff proposal revision is no longer current")
            if (
                order.project_id != message.project_id
                or not order.assigned_agent
                or message.sender not in {"lead", order.assigned_agent}
                or recipient == order.assigned_agent
            ):
                raise WorkOrderError("handoff does not match the current assignment")
            if order.state != "assigned":
                raise WorkOrderError("handoff requires an assigned order that has not started")
            self._assert_dependencies_complete(order)
            self.repository.save(replace(order, assigned_agent=recipient), order.revision)
            self.repository.append_event(
                self.bus.outcome_event(
                    message_id, recipient, ACCEPT_HANDOFF_EVENT, operator_id=operator_id
                )
            )
            notice = AgentMessage(
                type="task_assignment",
                sender="ryzhuk-os",
                recipient=recipient,
                summary=order.title,
                project_id=order.project_id,
                task_id=order.id,
                artifact_refs=order.artifact_refs,
                requested_action=order.objective,
                max_context_tokens=order.max_context_tokens,
                priority=order.priority,
                correlation_id=order.correlation_id or order.id,
                causation_id=message_id,
            )
            self.repository.append_event(self.bus.message_event(notice))
            updated = self.get(order.id)
        self.bus.notify(notice)
        return updated

    def start(self, work_order_id: str, *, expected: WorkOrder | None = None) -> WorkOrder:
        if expected is None:
            return self._transition(work_order_id, "in_progress", {"ready", "assigned"})
        current = self.get(work_order_id)
        if (
            expected.id != current.id
            or expected.revision != current.revision
            or expected.assigned_agent != current.assigned_agent
            or current.state not in {"ready", "assigned"}
        ):
            raise WorkOrderClaimError("work order is not runnable at the expected revision")
        updated = replace(current, state="in_progress")
        try:
            revision = self.repository.save(updated, expected_revision=current.revision)
        except ContractConflict as exc:
            raise WorkOrderClaimError("work order changed before claim") from exc
        return replace(updated, revision=revision)

    def block(self, work_order_id: str) -> WorkOrder:
        return self._transition(work_order_id, "blocked", {"assigned", "in_progress"})

    def complete(self, work_order_id: str, artifact_refs: tuple[str, ...] = ()) -> WorkOrder:
        order = self.get(work_order_id)
        if order.state not in {"assigned", "in_progress"}:
            raise WorkOrderError("only assigned/in_progress work orders can complete")
        updated = replace(
            order, state="completed", artifact_refs=tuple(dict.fromkeys(artifact_refs))
        )
        self.repository.save(updated, expected_revision=order.revision)
        return self.get(order.id)

    def retry(self, work_order_id: str) -> WorkOrder:
        """Return a failed/blocked order to the runnable state for bounded retry."""
        order = self.get(work_order_id)
        if order.state not in {"failed", "blocked"}:
            raise WorkOrderError("only failed/blocked work orders can retry")
        updated = replace(order, state="ready")
        self.repository.save(updated, expected_revision=order.revision)
        if order.assigned_agent:
            return self.assign(order.id, order.assigned_agent)
        return self.get(order.id)

    def fail(self, work_order_id: str) -> WorkOrder:
        return self._transition(work_order_id, "failed", {"assigned", "in_progress", "blocked"})

    def cancel(self, work_order_id: str) -> WorkOrder:
        order = self.get(work_order_id)
        if order.state in TERMINAL_STATES:
            raise WorkOrderError("work order is already terminal")
        return self._transition(work_order_id, "cancelled", {order.state})

    def _transition(self, work_order_id: str, target: str, allowed: set[str]) -> WorkOrder:
        order = self.get(work_order_id)
        if order.state not in allowed:
            raise WorkOrderError(f"cannot transition {order.state} -> {target}")
        self.repository.save(replace(order, state=target), expected_revision=order.revision)
        return self.get(order.id)

    def _assert_dependencies_complete(self, order: WorkOrder) -> None:
        for dependency_id in order.dependencies:
            dependency = self.get(dependency_id)
            if dependency.state != "completed":
                raise WorkOrderError(f"dependency {dependency_id} is not completed")
