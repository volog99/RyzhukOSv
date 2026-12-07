"""Dynamic workflow controller for adaptive agent missions.

Dynamic workflow means the mission graph can change from execution results:
branching, follow-up work, review loops, cancellation and replanning. Changes
are expressed as normal Work Orders, so Scheduler, Context Broker, checkpoints
and audit infrastructure remain the same.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable

from .graph_engineering import GraphEngineer, GraphError
from .work_orders import WorkOrder, WorkOrderEngine


class WorkflowAction(str, Enum):
    CONTINUE = "continue"
    BRANCH = "branch"
    RETRY = "retry"
    REVIEW = "review"
    BLOCK = "block"
    COMPLETE = "complete"


@dataclass(frozen=True)
class WorkflowSignal:
    work_order_id: str
    action: WorkflowAction
    reason: str = ""
    confidence: float = 1.0
    requested_capabilities: tuple[str, ...] = ()
    follow_up_objectives: tuple[str, ...] = ()
    acceptance_criteria: tuple[str, ...] = ()


@dataclass(frozen=True)
class DynamicPlan:
    source_work_order_id: str
    created_work_order_ids: tuple[str, ...]
    action: WorkflowAction
    graph_revision: int
    reason: str


class DynamicWorkflow:
    """Applies bounded workflow decisions while preserving graph invariants."""

    def __init__(
        self,
        work_orders: WorkOrderEngine,
        graph_engineer: GraphEngineer | None = None,
        *,
        max_branches_per_signal: int = 4,
    ):
        if max_branches_per_signal < 1:
            raise ValueError("max_branches_per_signal must be positive")
        self.work_orders = work_orders
        self.graph_engineer = graph_engineer or GraphEngineer(work_orders)
        self.max_branches_per_signal = max_branches_per_signal

    def apply(
        self,
        signal: WorkflowSignal,
        *,
        project_id: str,
        agent_selector: Callable[[str], str] | None = None,
    ) -> DynamicPlan:
        source = self.work_orders.get(signal.work_order_id)
        if source.project_id != project_id:
            raise GraphError("signal project does not match work order")
        if signal.action is WorkflowAction.BLOCK:
            if source.state in {"assigned", "in_progress"}:
                self.work_orders.block(source.id)
            return self._plan(signal, (), project_id, "workflow blocked")
        if signal.action is WorkflowAction.COMPLETE:
            return self._plan(signal, (), project_id, "workflow completed")
        if signal.action is WorkflowAction.RETRY:
            return self._create_followups(
                signal,
                source,
                project_id,
                prefix="Retry",
                objective_prefix="Retry after previous execution: ",
                agent_selector=agent_selector,
                dependency_required=False,
            )
        if signal.action in {WorkflowAction.BRANCH, WorkflowAction.REVIEW}:
            return self._create_followups(
                signal,
                source,
                project_id,
                prefix="Review" if signal.action is WorkflowAction.REVIEW else "Branch",
                objective_prefix="Continue workflow: ",
                agent_selector=agent_selector,
            )
        return self._plan(signal, (), project_id, "workflow continues")

    def _create_followups(
        self,
        signal: WorkflowSignal,
        source: WorkOrder,
        project_id: str,
        *,
        prefix: str,
        objective_prefix: str,
        agent_selector: Callable[[str], str] | None,
        dependency_required: bool = True,
    ) -> DynamicPlan:
        objectives = signal.follow_up_objectives[: self.max_branches_per_signal]
        if not objectives:
            raise GraphError("dynamic action requires at least one follow-up objective")
        created: list[WorkOrder] = []
        for index, objective in enumerate(objectives, start=1):
            capabilities = ", ".join(signal.requested_capabilities)
            title = f"{prefix} {index}: {objective[:72]}"
            if capabilities:
                title += f" [{capabilities}]"
            assigned = agent_selector(objective) if agent_selector else ""
            created.append(
                self.work_orders.create(
                    project_id=project_id,
                    title=title,
                    objective=objective_prefix + objective,
                    parent_id=source.id,
                    dependencies=(source.id,) if dependency_required else (),
                    acceptance_criteria=signal.acceptance_criteria,
                    assigned_agent=assigned,
                    priority=source.priority,
                    max_context_tokens=source.max_context_tokens,
                    budget_usd=source.budget_usd,
                )
            )
        graph = self.graph_engineer.build(project_id)
        return DynamicPlan(
            source.id, tuple(x.id for x in created), signal.action, graph.revision, signal.reason
        )

    def _plan(
        self,
        signal: WorkflowSignal,
        created: Iterable[str],
        project_id: str,
        reason: str,
    ) -> DynamicPlan:
        graph = self.graph_engineer.build(project_id)
        return DynamicPlan(
            signal.work_order_id, tuple(created), signal.action, graph.revision, reason
        )


__all__ = ["DynamicPlan", "DynamicWorkflow", "WorkflowAction", "WorkflowSignal"]
