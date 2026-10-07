"""Autonomous development cycle.

Coordinates scheduler execution and Dynamic Workflow until the mission reaches
a bounded terminal state. Decisions remain policy-driven; agents never mutate
the workflow graph directly.
"""

from __future__ import annotations

from dataclasses import dataclass

from .dynamic_workflow import DynamicWorkflow, WorkflowAction, WorkflowSignal
from .execution_engine import ExecutionEngine, ExecutionRecord
from .retry_policy import decide_retry


@dataclass(frozen=True)
class AutonomousCyclePolicy:
    max_cycles: int = 20
    max_retries_per_work_order: int = 2
    min_quality: float = 0.80
    review_on_low_quality: bool = True

    def __post_init__(self) -> None:
        if self.max_cycles < 1 or self.max_retries_per_work_order < 0:
            raise ValueError("cycle limits must be non-negative and positive")
        if not 0.0 <= self.min_quality <= 1.0:
            raise ValueError("min_quality must be between 0 and 1")


@dataclass(frozen=True)
class AutonomousCycleResult:
    cycles: int
    records: tuple[ExecutionRecord, ...]
    created_work_orders: tuple[str, ...]
    terminal: bool
    reason: str


class AutonomousDevelopmentLoop:
    """Run bounded execute -> evaluate -> review/retry -> execute cycles."""

    def __init__(
        self,
        *,
        engine: ExecutionEngine,
        workflow: DynamicWorkflow,
        policy: AutonomousCyclePolicy | None = None,
    ) -> None:
        self.engine = engine
        self.workflow = workflow
        self.policy = policy or AutonomousCyclePolicy()
        self._retries: dict[str, int] = {}

    def run(self, *, mission_id: str, project_id: str = "") -> AutonomousCycleResult:
        records: list[ExecutionRecord] = []
        created: list[str] = []

        for cycle in range(1, self.policy.max_cycles + 1):
            batch: tuple[ExecutionRecord, ...] = ()
            before = {
                order.id: order.state
                for order in self.engine.work_orders.list(project_id)
            }
            try:
                batch = self.engine.run_once(mission_id=mission_id, project_id=project_id)
                records.extend(batch)
            except Exception as exc:
                failed = [
                    order for order in self.engine.work_orders.list(project_id)
                    if order.state == "failed" and before.get(order.id) != "failed"
                ]
                if not failed:
                    return AutonomousCycleResult(
                        cycle, tuple(records), tuple(created), False, str(exc)
                    )
                for order in failed:
                    attempt = self._retries.get(order.id, 0)
                    decision = decide_retry(
                        exc,
                        attempt=attempt,
                        max_retries=self.policy.max_retries_per_work_order,
                        state_changed=True,
                    )
                    if decision.retry:
                        self._retries[order.id] = attempt + 1
                        plan = self.workflow.apply(
                            WorkflowSignal(
                                work_order_id=order.id,
                                action=WorkflowAction.RETRY,
                                reason=decision.reason,
                                follow_up_objectives=(order.objective,),
                                requested_capabilities=(),
                                acceptance_criteria=order.acceptance_criteria,
                            ),
                            project_id=project_id,
                            agent_selector=lambda _: order.assigned_agent,
                        )
                        created.extend(plan.created_work_order_ids)
                    else:
                        return AutonomousCycleResult(
                            cycle, tuple(records), tuple(created), False, decision.reason
                        )

            for record in batch if 'batch' in locals() else ():
                if record.state != "completed":
                    continue
                if (
                    self.policy.review_on_low_quality
                    and record.result.quality < self.policy.min_quality
                ):
                    plan = self.workflow.apply(
                        WorkflowSignal(
                            work_order_id=record.work_order_id,
                            action=WorkflowAction.REVIEW,
                            reason=(
                                f"quality {record.result.quality:.3f} below "
                                f"threshold {self.policy.min_quality:.3f}"
                            ),
                            confidence=record.result.quality,
                            follow_up_objectives=(
                                "independently review the produced artifact",
                            ),
                            requested_capabilities=("code-review",),
                            acceptance_criteria=(
                                "review findings are explicit and actionable",
                            ),
                        ),
                        project_id=project_id,
                        agent_selector=lambda _: "review-specialist",
                    )
                    created.extend(plan.created_work_order_ids)
            states = self.engine.work_orders.list(project_id)
            runnable = any(
                order.state in {"ready", "assigned"} for order in states
            )
            active = any(order.state == "in_progress" for order in states)
            if not runnable and not active:
                return AutonomousCycleResult(
                    cycle, tuple(records), tuple(created), True, "mission reached terminal frontier"
                )
        return AutonomousCycleResult(
            self.policy.max_cycles,
            tuple(records),
            tuple(created),
            False,
            "autonomous cycle budget exhausted",
        )


__all__ = ["AutonomousCyclePolicy", "AutonomousCycleResult", "AutonomousDevelopmentLoop"]
