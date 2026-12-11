"""End-to-end reuse-first recovery controller.

Policy only: execution remains in GovernedAgentRuntime and explicit adapters.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any, Callable

from .agent_execution import AgentCycle
from .contracts.common import ContractValidationError
from .model_escalation import RecoveryPlan
from .no_progress_guard import NoProgressGuard
from .quality_gate import GateDecision, QualityEvidence, evaluate
from .recovery_metrics import RecoveryMetrics
from .structured_output import validate
from .work_orders import WorkOrderClaimError


@dataclass(frozen=True)
class RecoveryOutcome:
    status: str
    final_cycle: AgentCycle
    attempts: int
    metrics: RecoveryMetrics
    reason: str = ""
    # S20: the no-progress guard state, saved by the caller with its checkpoint and
    # passed back through ``NoProgressGuard.restore`` on the next resume.
    progress: dict[str, Any] = field(default_factory=dict)


def cycle_progress_state(cycle: Any) -> dict[str, Any]:
    """What the no-progress guard measures in a cycle: never cost or timing."""
    return {
        "status": str(getattr(cycle, "status", "") or ""),
        "score": getattr(cycle, "score", 0),
        "result": getattr(cycle, "result", None) or {},
        "stages": getattr(cycle, "stages", None) or [],
    }


def _blocked_continuation_reason(child: Any) -> str:
    child_id = str(getattr(child, "id", "") or "")
    return (
        f"la continuazione {child_id} era gia' partita o pagata: da verificare prima di "
        "ripeterla; se non ha agito, sbloccala con «riprova dopo esito non confermato»"
    )


class RecoveryController:
    """Close the recovery loop without bypassing runtime governance.

    Recovery metrics are carried across continuation Work Orders so the whole
    recovery chain has one cumulative accounting record.
    """

    def __init__(self, runtime: Any, *, threshold: float = 0.80, max_attempts: int = 2):
        self.runtime = runtime
        self.threshold = threshold
        self.max_attempts = max(1, max_attempts)

    def recover(
        self,
        work_order_id: str,
        cycle: AgentCycle,
        adapter_factory: Callable[[str, AgentCycle], Any],
        *,
        budget_remaining_usd: Decimal | None = None,
        governor_decision: str = "deny",
        failure_class: str = "quality",
        escalation_count: int = 0,
        progress_guard: NoProgressGuard | None = None,
    ) -> RecoveryOutcome:
        # S20: a guard restored from a checkpoint keeps counting across a restart.
        guard = progress_guard if progress_guard is not None else NoProgressGuard(max_unchanged=2)
        outcome = self._recover(
            work_order_id,
            cycle,
            adapter_factory,
            budget_remaining_usd=budget_remaining_usd,
            governor_decision=governor_decision,
            failure_class=failure_class,
            escalation_count=escalation_count,
            progress_guard=guard,
        )
        return replace(outcome, progress=guard.snapshot())

    def _recover(
        self,
        work_order_id: str,
        cycle: AgentCycle,
        adapter_factory: Callable[[str, AgentCycle], Any],
        *,
        budget_remaining_usd: Decimal | None,
        governor_decision: str,
        failure_class: str,
        escalation_count: int,
        progress_guard: NoProgressGuard,
    ) -> RecoveryOutcome:
        current = cycle
        metrics = self.runtime.recovery_metric(work_order_id)
        if failure_class != "quality":
            return RecoveryOutcome(
                "stop", current, 0, metrics, "only quality failures permit recovery"
            )
        reuse_attempted = False

        for attempt in range(self.max_attempts):
            status = str(getattr(current, "status", "") or "")
            result = getattr(current, "result", None) or {}
            if status in {"blocked", "denied", "refused", "failed"} or any(
                result.get(flag) for flag in ("refusal", "refused", "policyBlocked")
            ):
                return RecoveryOutcome(
                    "stop",
                    current,
                    attempt,
                    metrics,
                    "a rejected or failed execution is not a quality retry",
                )
            progress = progress_guard.observe(cycle_progress_state(current))
            if progress.should_stop:
                return RecoveryOutcome(
                    "no_progress", current, attempt + 1, metrics, progress.reason
                )
            gate = self._quality_gate(current)
            if gate.decision == GateDecision.ACCEPT:
                return RecoveryOutcome("completed", current, attempt + 1, metrics, gate.reason)
            if gate.decision == GateDecision.REJECT:
                return RecoveryOutcome("rejected", current, attempt + 1, metrics, gate.reason)

            # Reuse is the first recovery action. After one insufficient reuse
            # attempt, route escalation instead of regenerating the same
            # result.
            if not reuse_attempted:
                plan: RecoveryPlan = self.runtime.plan_recovery(
                    work_order_id,
                    current,
                    escalation_count=escalation_count,
                    failure_class=failure_class,
                    governor_decision=governor_decision,
                    budget_remaining_usd=budget_remaining_usd,
                )
                if plan.action == "reuse":
                    # A resume never pays twice: an existing continuation is reused,
                    # and one with an unknown or paid outcome stops for verification.
                    child, decision = self._paid_continuation(work_order_id)
                    if child is not None and decision == "verify":
                        return RecoveryOutcome(
                            "verify",
                            current,
                            attempt + 1,
                            metrics,
                            _blocked_continuation_reason(child),
                        )
                    metrics = self.runtime.record_reuse_attempt(
                        work_order_id, plan, base_metrics=metrics
                    )
                    if child is None:
                        child = self.runtime.create_continuation_work_order(
                            work_order_id,
                            current,
                            plan,
                            budget_remaining_usd=budget_remaining_usd,
                        )
                    try:
                        current = self.runtime.execute(child.id, adapter_factory(child.id, current))
                    except WorkOrderClaimError:
                        # Another resume holds the same continuation: never a second call.
                        return RecoveryOutcome(
                            "verify",
                            current,
                            attempt + 1,
                            metrics,
                            _blocked_continuation_reason(child),
                        )
                    work_order_id = child.id
                    reuse_attempted = True
                    continue
                if plan.action != "escalate":
                    return RecoveryOutcome(plan.action, current, attempt + 1, metrics, plan.reason)

            order = self.runtime.work_orders.get(work_order_id)
            model = getattr(getattr(current, "proposal", None), "model_id", "")
            if not model:
                return RecoveryOutcome(
                    "blocked",
                    current,
                    attempt + 1,
                    metrics,
                    "escalation requires a resolvable current provider and model",
                )
            provider = self.runtime.provider_for_model(model)
            if not provider:
                return RecoveryOutcome(
                    "blocked",
                    current,
                    attempt + 1,
                    metrics,
                    "escalation requires a resolvable current provider and model",
                )
            try:
                decision = self.runtime.route_escalation(
                    order,
                    current_provider=provider,
                    current_model=model,
                    mission_spent_usd=metrics.actual_cost_usd,
                )
            except ContractValidationError as error:
                return RecoveryOutcome("blocked", current, attempt + 1, metrics, str(error))
            if not decision.allowed:
                return RecoveryOutcome(
                    "blocked", current, attempt + 1, metrics, decision.governor_reason
                )
            metrics = self.runtime.record_escalation_attempt(
                work_order_id, decision.estimated_cost_usd, base_metrics=metrics
            )
            current = self.runtime.execute(work_order_id, adapter_factory(work_order_id, current))
            escalation_count += 1

        # The last attempt already ran and was paid: judge it instead of discarding
        # it, otherwise an accepted result would be reported as a failure and redone.
        final = self._quality_gate(current)
        if final.decision == GateDecision.ACCEPT:
            return RecoveryOutcome("completed", current, self.max_attempts, metrics, final.reason)
        return RecoveryOutcome(
            "max_attempts",
            current,
            self.max_attempts,
            metrics,
            "recovery attempt limit reached",
        )

    def _paid_continuation(self, work_order_id: str) -> tuple[Any, str]:
        find = getattr(self.runtime, "paid_continuation", None)
        if not callable(find):
            return None, "fresh"
        return find(work_order_id)

    def _quality_gate(self, cycle: AgentCycle):
        result = getattr(cycle, "result", None) or {}
        schema_valid = True
        schema = result.get("outputSchema")
        if isinstance(schema, dict) and "output" in result:
            schema_valid = validate(result.get("output"), schema).valid
        evidence = QualityEvidence(
            verified=bool(result.get("verified", False)),
            evidence_count=max(0, int(result.get("evidenceCount") or 0)),
            contradictions=max(0, int(result.get("contradictions") or 0)),
            authorized=bool(result.get("authorized", True)),
            schema_valid=schema_valid,
        )
        return evaluate(
            score=getattr(cycle, "score", 0),
            risk_level=getattr(getattr(cycle, "proposal", None), "risk_level", "low"),
            evidence=evidence,
            quality_threshold=self.threshold,
        )
