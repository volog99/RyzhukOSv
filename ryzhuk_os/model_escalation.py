"""Reuse-first quality recovery and governed model escalation."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class ReuseAssessment:
    reusable_text: str
    reusable_fraction: float
    reason: str


@dataclass(frozen=True)
class RecoveryPlan:
    action: str
    objective: str
    reusable_context: str
    estimated_saved_input_tokens: int
    reason: str
    escalation_allowed: bool = False


class ResultReusePlanner:
    """Preserve useful output and request targeted continuation before regeneration."""

    def assess(self, result: dict[str, Any] | None) -> ReuseAssessment:
        result = result or {}
        parts = []
        for key in (
            "answer",
            "output",
            "result",
            "partial",
            "draft",
            "artifacts",
            "findings",
        ):
            value = result.get(key)
            if value is not None and str(value).strip():
                parts.append(f"{key}: {str(value).strip()}")
        text = "\n".join(parts)
        if not text:
            return ReuseAssessment("", 0.0, "no reusable result material")
        fraction = 0.75 if len(parts) >= 2 else 0.55
        return ReuseAssessment(
            text, fraction, "existing result contains reusable material"
        )

    def plan(
        self,
        *,
        objective: str,
        result: dict[str, Any] | None,
        score: float | None,
        threshold: float = 0.80,
        budget_remaining_usd: Decimal | None = None,
        can_escalate: bool = False,
    ) -> RecoveryPlan:
        assessment = self.assess(result)
        if float(score or 0.0) >= threshold:
            return RecoveryPlan(
                "stop", objective, assessment.reusable_text, 0, "quality threshold met"
            )
        if assessment.reusable_text:
            saved = max(1, len(assessment.reusable_text) // 4)
            continuation = (
                f"{objective}\nContinue from the reusable result below. Do not regenerate correct parts; "
                f"verify them, fix only deficient parts, and complete remaining requirements.\n"
                f"Reusable result:\n{assessment.reusable_text}"
            )
            return RecoveryPlan(
                "reuse",
                continuation,
                assessment.reusable_text,
                saved,
                "partial result is reusable; repair/continue before escalation",
            )
        if (
            can_escalate
            and budget_remaining_usd is not None
            and budget_remaining_usd > 0
        ):
            return RecoveryPlan(
                "escalate",
                objective,
                "",
                0,
                "no reusable material; governed escalation permitted",
                True,
            )
        return RecoveryPlan(
            "stop",
            objective,
            "",
            0,
            "insufficient result and no reusable material or escalation budget",
        )


class ModelEscalationController:
    """Policy controller; actual model execution remains governed elsewhere."""

    def __init__(self, *, threshold: float = 0.80, max_escalations: int = 1):
        self.threshold = threshold
        self.max_escalations = max_escalations

    def decide(
        self,
        *,
        objective: str,
        result: dict[str, Any] | None,
        score: float | None,
        escalation_count: int = 0,
        budget_remaining_usd: Decimal | None = None,
        governor_decision: str = "deny",
        failure_class: str = "quality",
    ) -> RecoveryPlan:
        if failure_class in {"security", "policy", "authorization"}:
            return RecoveryPlan(
                "stop", objective, "", 0, f"{failure_class} failure cannot be bypassed"
            )
        if escalation_count >= self.max_escalations:
            return RecoveryPlan(
                "stop", objective, "", 0, "maximum escalation count reached"
            )
        return ResultReusePlanner().plan(
            objective=objective,
            result=result,
            score=score,
            threshold=self.threshold,
            budget_remaining_usd=budget_remaining_usd,
            can_escalate=governor_decision == "allow",
        )
