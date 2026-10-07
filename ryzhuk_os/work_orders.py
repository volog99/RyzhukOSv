"""Canonical work orders for multi-agent execution.

Work orders are the durable unit of work above the legacy/UI task queue.
They are stored through ContractRepository and communicate through AgentMessageBus.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace

from .agent_message_bus import AgentMessage, AgentMessageBus
from .contract_store import ContractRepository
from .contracts.codec import register_contract
from .contracts.common import ContractValidationError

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
    budget_usd: float = 0.0
    state: str = "draft"
    correlation_id: str = ""
    revision: int = 0
    updated_at: str = ""

    CONTRACT_TYPE = "execution-work-order"

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.title.strip() or not self.objective.strip():
            raise ContractValidationError(
                "work order id, title and objective are required"
            )
        if not self.project_id.strip():
            raise ContractValidationError("project_id is required")
        if self.state not in WORK_ORDER_STATES:
            raise ContractValidationError("unknown work order state: " + self.state)
        if self.priority not in ("low", "normal", "high", "urgent"):
            raise ContractValidationError("unknown priority: " + self.priority)
        if self.max_context_tokens < 0 or self.budget_usd < 0:
            raise ContractValidationError(
                "context budget and cost budget cannot be negative"
            )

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
            state=str(data.get("state", "draft")),
            correlation_id=str(data.get("correlationId", "")),
            revision=int(data.get("revision", 0)),
            updated_at=str(data.get("updatedAt", "")),
        )


register_contract(WorkOrder.CONTRACT_TYPE, "1.0", WorkOrder)


class WorkOrderError(ValueError):
    pass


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
    ) -> WorkOrder:
        order = WorkOrder(
            id="wo_" + uuid.uuid4().hex,
            title=title.strip(),
            objective=objective.strip(),
            project_id=project_id.strip(),
            parent_id=parent_id,
            dependencies=tuple(dict.fromkeys(dependencies)),
            acceptance_criteria=tuple(
                x.strip() for x in acceptance_criteria if x.strip()
            ),
            priority=priority,
            max_context_tokens=max_context_tokens,
            budget_usd=budget_usd,
            assigned_agent=assigned_agent,
            state="ready",
        )
        self.repository.save(order)
        if assigned_agent:
            self.assign(order.id, assigned_agent)
        return self.get(order.id)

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
        order = self.get(work_order_id)
        if order.state not in {"ready", "assigned"}:
            raise WorkOrderError("only ready/assigned work orders can be assigned")
        if not agent_id.strip():
            raise WorkOrderError("agent_id is required")
        self._assert_dependencies_complete(order)
        updated = replace(order, assigned_agent=agent_id.strip(), state="assigned")
        self.repository.save(updated, expected_revision=order.revision)
        self.bus.publish(
            AgentMessage(
                type="task_assignment",
                sender="ryzhuk-os",
                recipient=agent_id.strip(),
                summary=order.title,
                project_id=order.project_id,
                task_id=order.id,
                artifact_refs=order.artifact_refs,
                requested_action=order.objective,
                max_context_tokens=order.max_context_tokens,
                priority=order.priority,
                correlation_id=order.correlation_id or order.id,
            )
        )
        return self.get(order.id)

    def start(self, work_order_id: str) -> WorkOrder:
        return self._transition(work_order_id, "in_progress", {"ready", "assigned"})

    def block(self, work_order_id: str) -> WorkOrder:
        return self._transition(work_order_id, "blocked", {"assigned", "in_progress"})

    def complete(
        self, work_order_id: str, artifact_refs: tuple[str, ...] = ()
    ) -> WorkOrder:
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
        return self._transition(
            work_order_id, "failed", {"assigned", "in_progress", "blocked"}
        )

    def cancel(self, work_order_id: str) -> WorkOrder:
        order = self.get(work_order_id)
        if order.state in TERMINAL_STATES:
            raise WorkOrderError("work order is already terminal")
        return self._transition(work_order_id, "cancelled", {order.state})

    def _transition(
        self, work_order_id: str, target: str, allowed: set[str]
    ) -> WorkOrder:
        order = self.get(work_order_id)
        if order.state not in allowed:
            raise WorkOrderError(f"cannot transition {
                    order.state} -> {target}")
        self.repository.save(
            replace(order, state=target), expected_revision=order.revision
        )
        return self.get(order.id)

    def _assert_dependencies_complete(self, order: WorkOrder) -> None:
        for dependency_id in order.dependencies:
            dependency = self.get(dependency_id)
            if dependency.state != "completed":
                raise WorkOrderError(f"dependency {dependency_id} is not completed")
