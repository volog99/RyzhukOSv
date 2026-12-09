"""Autonomous execution cycle for scheduled agent work."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .agent_orchestrator import PromptPackage
from .dynamic_workflow import DynamicWorkflow, WorkflowAction, WorkflowSignal
from .lead_agent import LeadAgent
from .long_running_runtime import CheckpointKind, LongRunningRuntime
from .model_gateway import Gateway
from .model_routing import RoutingDecision, route
from .retry_policy import decide_retry, state_hash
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
    max_retries: int = 2
    min_quality: float = 0.0
    auto_review: bool = True


@dataclass(frozen=True)
class ExecutionRecord:
    work_order_id: str
    agent_id: str
    routing: RoutingDecision
    result: AgentExecutionResult
    state: str
    active_skills: tuple[str, ...] = ()
    authorized_tools: tuple[str, ...] = ()
    attempts: int = 1
    review_work_order_ids: tuple[str, ...] = ()


class ExecutionEngine:
    """Runs bounded agent execution with retry, review and durable checkpoints."""

    def __init__(
        self,
        *,
        lead: LeadAgent,
        work_orders: WorkOrderEngine,
        runtime: LongRunningRuntime,
        executor: AgentExecutor,
        gateway: Gateway | None = None,
        workflow: DynamicWorkflow | None = None,
        policy: ExecutionPolicy | None = None,
    ):
        self.lead = lead
        self.work_orders = work_orders
        self.runtime = runtime
        self.executor = executor
        self.gateway = gateway or Gateway()
        self.workflow = workflow
        self.policy = policy or ExecutionPolicy()
        if self.policy.max_retries < 0:
            raise ValueError("max_retries cannot be negative")
        if not 0.0 <= self.policy.min_quality <= 1.0:
            raise ValueError("min_quality must be between 0 and 1")
        self.skill_policy = SkillToolPolicy(default_model_alias=self.policy.model_alias)
        self.scheduler = DependencyScheduler(work_orders, max_parallel=self.policy.max_parallel)

    def run_once(self, *, mission_id: str, project_id: str = "") -> tuple[ExecutionRecord, ...]:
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

    def run_until_idle(
        self, *, mission_id: str, project_id: str = "", max_cycles: int = 100
    ) -> tuple[ExecutionRecord, ...]:
        """Drain the runnable frontier through dynamic follow-ups, bounded by cycles."""
        if max_cycles < 1:
            raise ValueError("max_cycles must be positive")
        records: list[ExecutionRecord] = []
        for _ in range(max_cycles):
            batch = self.run_once(mission_id=mission_id, project_id=project_id)
            if not batch:
                return tuple(records)
            records.extend(batch)
        raise RuntimeError("execution cycle budget exhausted")

    def _run_order(self, mission_id: str, order: WorkOrder) -> ExecutionRecord:
        agent = self.lead.agents[order.assigned_agent]
        last_routing: RoutingDecision | None = None
        last_plan = None
        repeated_failures: set[str] = set()

        for attempt in range(1, self.policy.max_retries + 2):
            current = self.work_orders.get(order.id)
            if current.state != "in_progress":
                self.work_orders.start(order.id)
            self.lead.concurrency.activate(agent.agent_id, order.id)
            sequence = attempt * 2 - 2
            self.runtime.save(
                mission_id=mission_id,
                work_order_id=order.id,
                sequence=sequence,
                kind=CheckpointKind.START if attempt == 1 else CheckpointKind.PROGRESS,
                objective=order.objective,
                state="in_progress",
                next_actions=("prepare prompt",),
                summary="execution started" if attempt == 1 else f"retry attempt {attempt}",
            )
            try:
                plan = self.skill_policy.resolve(agent=agent, order=order, need=order.objective)
                prompt = self.lead.prepare_prompt(order.id, agent.agent_id, need=order.objective)
                routing = route(
                    self.skill_policy.route_request(plan=plan, agent=agent, order=order),
                    gateway=self.gateway,
                )
                # Prompt and execution record must describe the same resolved plan.
                from dataclasses import replace

                prompt = replace(
                    prompt,
                    authorized_tools=plan.authorized_tools,
                    model_alias=plan.model_alias,
                )
                last_plan = plan
                last_routing = routing
                result = self.executor.execute(prompt=prompt, routing=routing)

                if result.blockers:
                    self.work_orders.block(order.id)
                    state, kind = "blocked", CheckpointKind.BLOCKED
                    self.runtime.save(
                        mission_id=mission_id,
                        work_order_id=order.id,
                        sequence=sequence + 1,
                        kind=kind,
                        objective=order.objective,
                        state=state,
                        blockers=result.blockers,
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
                        attempt,
                    )

                self.work_orders.complete(order.id, result.artifact_refs)
                review_ids: tuple[str, ...] = ()
                if (
                    self.workflow is not None
                    and self.policy.auto_review
                    and result.quality < self.policy.min_quality
                ):
                    review = self.workflow.apply(
                        WorkflowSignal(
                            work_order_id=order.id,
                            action=WorkflowAction.REVIEW,
                            reason=f"quality {result.quality:.3f} below threshold",
                            confidence=result.quality,
                            requested_capabilities=("code-review",),
                            follow_up_objectives=(
                                "independently review the completed result and identify corrections",
                            ),
                        ),
                        project_id=order.project_id,
                        agent_selector=lambda _: "review-specialist",
                    )
                    review_ids = review.created_work_order_ids

                self.runtime.save(
                    mission_id=mission_id,
                    work_order_id=order.id,
                    sequence=sequence + 1,
                    kind=CheckpointKind.COMPLETE,
                    objective=order.objective,
                    state="completed",
                    completed=(order.id,),
                    artifact_refs=result.artifact_refs,
                    context_refs=result.context_refs,
                    summary=result.summary,
                    token_spent=result.token_spent,
                )
                return ExecutionRecord(
                    order.id,
                    agent.agent_id,
                    routing,
                    result,
                    "completed",
                    plan.active_skills,
                    plan.authorized_tools,
                    attempt,
                    review_ids,
                )
            except Exception as exc:
                fingerprint = state_hash((type(exc).__name__, str(exc)))
                retry = decide_retry(
                    exc,
                    attempt=attempt - 1,
                    max_retries=self.policy.max_retries,
                    state_changed=fingerprint not in repeated_failures,
                )
                repeated_failures.add(fingerprint)
                if retry.retry:
                    self.work_orders.fail(order.id)
                    self.work_orders.retry(order.id)
                    self.runtime.save(
                        mission_id=mission_id,
                        work_order_id=order.id,
                        sequence=sequence + 1,
                        kind=CheckpointKind.HANDOFF,
                        objective=order.objective,
                        state="retrying",
                        next_actions=(f"retry because {retry.reason}",),
                        summary=str(exc),
                    )
                    continue
                self.work_orders.fail(order.id)
                self.runtime.save(
                    mission_id=mission_id,
                    work_order_id=order.id,
                    sequence=sequence + 1,
                    kind=CheckpointKind.BLOCKED,
                    objective=order.objective,
                    state="failed",
                    blockers=(f"{retry.kind.value}: {retry.reason}",),
                    summary=str(exc),
                )
                if last_routing is None or last_plan is None:
                    raise
                failure_result = AgentExecutionResult(
                    summary=str(exc),
                    blockers=(f"{retry.kind.value}: {retry.reason}",),
                    provider=last_routing.provider,
                    model_id=last_routing.chosen_id,
                )
                return ExecutionRecord(
                    order.id,
                    agent.agent_id,
                    last_routing,
                    failure_result,
                    "failed",
                    last_plan.active_skills,
                    last_plan.authorized_tools,
                    attempt,
                )
            finally:
                self.lead.concurrency.deactivate(agent.agent_id, order.id)

        raise RuntimeError("execution retry loop exited unexpectedly")


__all__ = [
    "AgentExecutionResult",
    "AgentExecutor",
    "ExecutionEngine",
    "ExecutionPolicy",
    "ExecutionRecord",
]
