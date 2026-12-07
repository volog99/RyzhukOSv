"""Director/Orchestrator for multi-agent coordination.

The Director owns orchestration, not agent reasoning. It turns an approved
work plan into Work Orders, validates dependencies, and lets the Work Order
Engine + Message Bus perform delivery. No common chat is required.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .context_broker import ContextBroker, ContextRequest
from .contract_store import ContractRepository
from .work_orders import WorkOrder, WorkOrderEngine


@dataclass(frozen=True)
class WorkProposal:
    key: str
    title: str
    objective: str
    depends_on: tuple[str, ...] = ()
    acceptance_criteria: tuple[str, ...] = ()
    assigned_agent: str = ""
    priority: str = "normal"
    max_context_tokens: int = 0
    budget_usd: float = 0.0


@dataclass(frozen=True)
class ExecutionPlan:
    id: str
    project_id: str
    objective: str
    work_orders: tuple[WorkOrder, ...]


class DirectorError(ValueError):
    pass


class Director:
    """Coordinates approved proposals into one durable execution graph.

    Planning may be produced by an AI elsewhere, but the Director only accepts
    an explicit proposal set. This keeps orchestration deterministic and
    auditable and prevents the Director from silently inventing actions.
    """

    def __init__(
        self,
        repository: ContractRepository,
        work_orders: WorkOrderEngine,
        context_broker: ContextBroker,
    ):
        self.repository = repository
        self.work_orders = work_orders
        self.context_broker = context_broker

    def create_plan(
        self,
        *,
        project_id: str,
        objective: str,
        proposals: Iterable[WorkProposal],
        plan_id: str = "",
    ) -> ExecutionPlan:
        proposals = tuple(proposals)
        if not project_id.strip() or not objective.strip():
            raise DirectorError("project_id and objective are required")
        if not proposals:
            raise DirectorError("at least one work proposal is required")

        keys = [proposal.key.strip() for proposal in proposals]
        if any(not key for key in keys) or len(keys) != len(set(keys)):
            raise DirectorError("proposal keys must be non-empty and unique")

        proposal_keys = set(keys)
        for proposal in proposals:
            unknown = set(proposal.depends_on) - proposal_keys
            if unknown:
                raise DirectorError(
                    f"proposal {proposal.key} has unknown dependencies: {sorted(unknown)}"
                )

        self._assert_acyclic(proposals)
        ids: dict[str, str] = {}
        created: list[WorkOrder] = []

        for proposal in proposals:
            dependencies = tuple(ids[key] for key in proposal.depends_on)
            order = self.work_orders.create(
                project_id=project_id,
                title=proposal.title,
                objective=proposal.objective,
                dependencies=dependencies,
                acceptance_criteria=proposal.acceptance_criteria,
                priority=proposal.priority,
                max_context_tokens=proposal.max_context_tokens,
                budget_usd=proposal.budget_usd,
            )
            ids[proposal.key] = order.id
            created.append(order)

        # Assignment is deliberately a second phase: all dependency IDs exist
        # before any agent receives an order.
        for proposal in proposals:
            if proposal.assigned_agent and not proposal.depends_on:
                self.work_orders.assign(ids[proposal.key], proposal.assigned_agent)

        return ExecutionPlan(
            id=plan_id.strip() or "plan_" + project_id + "_" + str(len(created)),
            project_id=project_id,
            objective=objective,
            work_orders=tuple(self.work_orders.get(order.id) for order in created),
        )

    def request_context(
        self,
        *,
        agent_id: str,
        project_id: str,
        need: str,
        task_id: str = "",
        max_tokens: int = 1000,
    ):
        return self.context_broker.request(
            ContextRequest(
                requester=agent_id,
                need=need,
                project_id=project_id,
                task_id=task_id,
                max_answer_tokens=max_tokens,
            )
        )

    @staticmethod
    def _assert_acyclic(proposals: tuple[WorkProposal, ...]) -> None:
        graph = {proposal.key: proposal.depends_on for proposal in proposals}
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(key: str) -> None:
            if key in visiting:
                raise DirectorError("cyclic work proposal dependency: " + key)
            if key in visited:
                return
            visiting.add(key)
            for dependency in graph[key]:
                visit(dependency)
            visiting.remove(key)
            visited.add(key)

        for key in graph:
            visit(key)
