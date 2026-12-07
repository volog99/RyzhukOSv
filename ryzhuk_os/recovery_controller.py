"""End-to-end reuse-first recovery controller.

Policy only: execution remains in GovernedAgentRuntime and explicit adapters.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable

from .agent_execution import AgentCycle
from .contracts.common import ContractValidationError
from .model_escalation import RecoveryPlan
from .no_progress_guard import NoProgressGuard
from .quality_gate import GateDecision, QualityEvidence, evaluate
from .recovery_metrics import RecoveryMetrics
from .structured_output import validate


@dataclass(frozen=True)
class RecoveryOutcome:
    status: str
    final_cycle: AgentCycle
    attempts: int
    metrics: RecoveryMetrics
    reason: str = ""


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
    ) -> RecoveryOutcome:
        current = cycle
        metrics = self.runtime.recovery_metric(work_order_id)
        if failure_class != "quality":
            return RecoveryOutcome(
                "stop", current, 0, metrics, "only quality failures permit recovery"
            )
        reuse_attempted = False
        progress_guard = NoProgressGuard(max_unchanged=2)

        for attempt in range(self.max_attempts):
            if current.status in {"blocked", "denied", "refused", "failed"} or any(
                current.result.get(flag) for flag in ("refusal", "refused", "policyBlocked")
            ):
                return RecoveryOutcome(
                    "stop", current, attempt, metrics, "a rejected or failed execution is not a quality retry"
                )
            progress = progress_guard.observe(
                {
                    "status": current.status,
                    "score": current.score,
                    "result": current.result,
                    "stages": current.stages,
                }
            )
            if progress.should_stop:
                return RecoveryOutcome(
                    "no_progress", current, attempt + 1, metrics, progress.reason
                )
            gate = self._quality_gate(current)
            if gate.decision == GateDecision.ACCEPT:
                return RecoveryOutcome(
                    "completed", current, attempt + 1, metrics, gate.reason
                )
            if gate.decision == GateDecision.REJECT:
                return RecoveryOutcome(
                    "rejected", current, attempt + 1, metrics, gate.reason
                )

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
                    metrics = self.runtime.record_reuse_attempt(
                        work_order_id, plan, base_metrics=metrics
                    )
                    child = self.runtime.create_continuation_work_order(
                        work_order_id,
                        current,
                        plan,
                        budget_remaining_usd=budget_remaining_usd,
                    )
                    current = self.runtime.execute(
                        child.id, adapter_factory(child.id, current)
                    )
                    work_order_id = child.id
                    reuse_attempted = True
                    continue
                if plan.action != "escalate":
                    return RecoveryOutcome(
                        plan.action, current, attempt + 1, metrics, plan.reason
                    )

            order = self.runtime.work_orders.get(work_order_id)
            model = current.proposal.model_id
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
            current = self.runtime.execute(
                work_order_id, adapter_factory(work_order_id, current)
            )
            escalation_count += 1

        return RecoveryOutcome(
            "max_attempts",
            current,
            self.max_attempts,
            metrics,
            "recovery attempt limit reached",
        )

    def _quality_gate(self, cycle: AgentCycle):
        result = cycle.result or {}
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
            score=cycle.score,
            risk_level=cycle.proposal.risk_level,
            evidence=evidence,
            quality_threshold=self.threshold,
        )
