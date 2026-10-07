""""Execution engine connecting scheduling, prompts, routing and checkpoints.

Provider calls are injected through AgentExecutor. This keeps Ryzhuk OS
testable/offline while allowing a real provider adapter to be plugged in.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .agent_orchestrator import LeadAgent, PromptPackage
from .long_running_runtime import CheckpointKind, LongRunningRuntime
from .model_gateway import Gateway
from .model_routing import RoutingDecision, route
from .scheduler import DependencyScheduler
from .skill_tool_policy import SkillToolPolicy
from .work_orders import WorkOrder, WorkOrderEngine


@dataclass(frozen=True)
class AgentExecutionResult:
    summary: str
    artifact_refs: tuple[str, ...] = ()
    context_refs: tuple[str, ...] = ()
    blockers: tuple[str, ...] = ()
    token_spent: int = 0
    quality: float = 1.0
    provider: str = ""
    model_id: str = ""


class AgentExecutor(Protocol):
    def execute(
        self, *, prompt: PromptPackage, routing: RoutingDecision
    ) -> AgentExecutionResult: ...


@dataclass(frozen=True)
class ExecutionPolicy:
    model_alias: str = "coding-strong"
    max_parallel: int = 4
    checkpoint_every_steps: int = 5


@dataclass(frozen=True)
class ExecutionRecord:
    work_order_id: str
    agent_id: str
    routing: RoutingDecision
    result: AgentExecutionResult
    state: str
    active_skills: tuple[str, ...] = ()
    authorized_tools: tuple[str, ...] = ()


class ExecutionEngine:
    """Runs a scheduler frontier and preserves resumable execution state."""

    def __init__(
        self,
        *,
        lead: LeadAgent,
        work_orders: WorkOrderEngine,
        runtime: LongRunningRuntime,
        executor: AgentExecutor,
        gateway: Gateway | None = None,
        policy: ExecutionPolicy | None = None,
    ):
        self.lead = lead
        self.work_orders = work_orders
        self.runtime = runtime
        self.executor = executor
        self.gateway = gateway or Gateway()
        self.policy = policy or ExecutionPolicy()
        self.skill_policy = SkillToolPolicy(default_model_alias=self.policy.model_alias)
        self.scheduler = DependencyScheduler(
            work_orders, max_parallel=self.policy.max_parallel
        )

    def run_once(
        self, *, mission_id: str, project_id: str = ""
    ) -> tuple[ExecutionRecord, ...]:
        records: list[ExecutionRecord] = []
        for work_order_id in self.scheduler.snapshot(project_id).runnable:
            order = self.work_orders.get(work_order_id)
            if not order.assigned_agent or order.assigned_agent not in self.lead.agents:
                continue
            if not self.scheduler.acquire(work_order_id):
                continue
            try:
                records.append(self._run_order(mission_id, order))
            finally:
                self.scheduler.release(work_order_id)
        return tuple(records)

    def _run_order(self, mission_id: str, order: WorkOrder) -> ExecutionRecord:
        agent = self.lead.agents[order.assigned_agent]
        self.work_orders.start(order.id)
        self.lead.lifecycle.activate(agent.agent_id, order.id)
        self.runtime.save(
            mission_id=mission_id,
            work_order_id=order.id,
            sequence=0,
            kind=CheckpointKind.START,
            objective=order.objective,
            state="in_progress",
            next_actions=("prepare prompt",),
            summary="execution started",
        )
        try:
            plan = self.skill_policy.resolve(
                agent=agent,
                order=order,
                need=order.objective,
            )
            prompt = self.lead.prepare_prompt(
                order.id, agent.agent_id, need=order.objective
            )
            routing = route(
                self.skill_policy.route_request(
                    plan=plan,
                    agent=agent,
                    order=order,
                ),
                gateway=self.gateway,
            )
            result = self.executor.execute(prompt=prompt, routing=routing)
            if result.blockers:
                self.work_orders.block(order.id)
                state, kind = "blocked", CheckpointKind.BLOCKED
                blockers = result.blockers
            else:
                self.work_orders.complete(order.id, result.artifact_refs)
                state, kind = "completed", CheckpointKind.COMPLETE
                blockers = ()
            self.runtime.save(
                mission_id=mission_id,
                work_order_id=order.id,
                sequence=1,
                kind=kind,
                objective=order.objective,
                state=state,
                completed=(order.id,) if not blockers else (),
                artifact_refs=result.artifact_refs,
                context_refs=result.context_refs,
                blockers=blockers,
                summary=result.summary,
                token_spent=result.token_spent,
            )
            return ExecutionRecord(
                order.id,
                agent.agent_id,
                routing,
                result,
                state,
                plan.active_skills,
                plan.authorized_tools,
            )
        except Exception:
            self.work_orders.fail(order.id)
            self.runtime.save(
                mission_id=mission_id,
                work_order_id=order.id,
                sequence=1,
                kind=CheckpointKind.BLOCKED,
                objective=order.objective,
                state="failed",
                blockers=("execution failure; inspect executor/provider logs",),
                summary="execution failed",
            )
            raise
        finally:
            self.lead.lifecycle.deactivate(agent.agent_id, order.id)


__all__ = [
    "AgentExecutionResult",
    "AgentExecutor",
    "ExecutionEngine",
    "ExecutionPolicy",
    "ExecutionRecord",
]
"