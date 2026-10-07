"""Bounded autonomous execution cycle.

The cycle composes the existing Scheduler, ExecutionEngine, RetryPolicy and
DynamicWorkflow. It keeps review decisions explicit and turns rejected
completed work into normal correction Work Orders.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .execution_engine import ExecutionEngine, ExecutionRecord
from .retry_policy import decide_retry
from .work_orders import WorkOrderEngine


@dataclass(frozen=True)
class ReviewOutcome:
    approved: bool
    findings: tuple[str, ...] = ()
    score: float | None = None

    def __post_init__(self) -> None:
        if self.score is not None and not 0.0 <= self.score <= 1.0:
            raise ValueError("review score must be between 0 and 1")
        if not self.approved and not self.findings:
            raise ValueError("rejected review requires findings")


@dataclass(frozen=True)
class CyclePolicy:
    max_execution_attempts: int = 3
    require_review: bool = True
    max_corrections: int = 3

    def __post_init__(self) -> None:
        if self.max_execution_attempts < 1:
            raise ValueError("max_execution_attempts must be positive")
        if self.max_corrections < 0:
            raise ValueError("max_corrections cannot be negative")


@dataclass(frozen=True)
class CycleEvent:
    work_order_id: str
    event: str
    attempt: int
    detail: str = ""
    created_work_order_id: str = ""


class AutonomousWorkCycle:
    """Executes work, reviews it, and creates bounded correction work."""

    def __init__(
        self,
        *,
        engine: ExecutionEngine,
        work_orders: WorkOrderEngine,
        reviewer: Callable[[ExecutionRecord], ReviewOutcome] | None = None,
        policy: CyclePolicy | None = None,
    ) -> None:
        self.engine = engine
        self.work_orders = work_orders
        self.reviewer = reviewer
        self.policy = policy or CyclePolicy()

    def run(
        self,
        *,
        mission_id: str,
        project_id: str,
        max_cycles: int = 32,
    ) -> tuple[CycleEvent, ...]:
        if max_cycles < 1:
            raise ValueError("max_cycles must be positive")
        events: list[CycleEvent] = []
        corrections = 0
        attempts: dict[str, int] = {}

        for _ in range(max_cycles):
            try:
                records = self.engine.run_once(
                    mission_id=mission_id,
                    project_id=project_id,
                )
            except Exception as exc:
                failed = self.work_orders.list(project_id, state="failed")
                if not failed:
                    raise
                order = failed[-1]
                attempt = attempts.get(order.id, 0) + 1
                attempts[order.id] = attempt
                decision = decide_retry(
                    exc,
                    attempt=attempt,
                    max_retries=self.policy.max_execution_attempts - 1,
                    state_changed=True,
                )
                if decision.retry:
                    self.work_orders.retry(order.id)
                    events.append(
                        CycleEvent(
                            order.id,
                            "execution_retry",
                            2,
                            decision.reason,
                        )
                    )
                    continue
                events.append(
                    CycleEvent(
                        order.id,
                        "execution_failed",
                        1,
                        decision.reason,
                    )
                )
                continue
            if not records:
                break

            progress = False
            for record in records:
                progress = True
                events.append(
                    CycleEvent(
                        record.work_order_id,
                        "executed",
                        1,
                        record.result.summary,
                    )
                )

                if record.state != "completed":
                    events.append(
                        CycleEvent(
                            record.work_order_id,
                            "blocked",
                            1,
                            "; ".join(record.result.blockers),
                        )
                    )
                    continue

                if not self.policy.require_review:
                    events.append(
                        CycleEvent(record.work_order_id, "accepted", 1)
                    )
                    continue

                if self.reviewer is None:
                    events.append(
                        CycleEvent(
                            record.work_order_id,
                            "review_required",
                            1,
                            "no reviewer configured; cycle stops safely",
                        )
                    )
                    return tuple(events)

                outcome = self.reviewer(record)
                if outcome.approved:
                    events.append(
                        CycleEvent(
                            record.work_order_id,
                            "review_approved",
                            1,
                            score_text(outcome.score),
                        )
                    )
                    continue

                if corrections >= self.policy.max_corrections:
                    events.append(
                        CycleEvent(
                            record.work_order_id,
                            "review_rejected_budget_exhausted",
                            1,
                            "; ".join(outcome.findings),
                        )
                    )
                    continue

                correction = self.work_orders.create(
                    project_id=project_id,
                    title=f"Correction: {record.work_order_id}",
                    objective=(
                        "Correct the completed work based on independent review findings: "
                        + "; ".join(outcome.findings)
                    ),
                    parent_id=record.work_order_id,
                    dependencies=(record.work_order_id,),
                    acceptance_criteria=(
                        "Address every independent review finding.",
                        *self.work_orders.get(record.work_order_id).acceptance_criteria,
                    ),
                    assigned_agent=self.work_orders.get(
                        record.work_order_id
                    ).assigned_agent,
                    priority=self.work_orders.get(record.work_order_id).priority,
                    max_context_tokens=self.work_orders.get(
                        record.work_order_id
                    ).max_context_tokens,
                    budget_usd=self.work_orders.get(
                        record.work_order_id
                    ).budget_usd,
                )
                corrections += 1
                events.append(
                    CycleEvent(
                        correction.id,
                        "correction_created",
                        1,
                        "; ".join(outcome.findings),
                        correction.id,
                    )
                )

            if not progress:
                break

        return tuple(events)


def score_text(score: float | None) -> str:
    return "" if score is None else f"review_score={score:.3f}"


__all__ = ["AutonomousWorkCycle", "CycleEvent", "CyclePolicy", "ReviewOutcome"]
