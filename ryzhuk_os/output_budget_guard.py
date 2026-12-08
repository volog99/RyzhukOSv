"""Safe dynamic output budgeting built on the existing TokenBudgeter.

The guard only reduces an already-approved output budget. It never raises hard
caps and never reduces below the configured safety floor. Completion and
remaining-work signals are explicit so callers do not guess from model output.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .token_budget import TokenBudget


@dataclass(frozen=True)
class OutputBudgetDecision:
    requested_tokens: int
    allowed_tokens: int
    reason: str


class OutputBudgetGuard:
    def __init__(self, *, minimum_tokens: int = 128, hard_cap: int = 8000) -> None:
        if minimum_tokens < 1 or hard_cap < minimum_tokens:
            raise ValueError("invalid output budget bounds")
        self.minimum_tokens = minimum_tokens
        self.hard_cap = hard_cap

    def constrain(
        self,
        budget: TokenBudget,
        *,
        remaining_work_fraction: float = 1.0,
        completion_confidence: float = 0.0,
        deterministic_short_answer: bool = False,
    ) -> OutputBudgetDecision:
        requested = max(0, min(self.hard_cap, budget.output_tokens))
        work = min(1.0, max(0.0, remaining_work_fraction))
        confidence = min(1.0, max(0.0, completion_confidence))

        if deterministic_short_answer:
            target = self.minimum_tokens
            reason = "deterministic short-answer mode"
        else:
            # Reduce only when there is explicit evidence that little work
            # remains. Confidence alone never authorizes a zero/unsafe budget.
            reduction = max(0.0, 1.0 - (0.5 * confidence + 0.5 * work))
            target = int(requested * (1.0 - reduction))
            target = max(self.minimum_tokens, target)
            reason = "bounded by explicit remaining-work and completion signals"

        allowed = min(requested, self.hard_cap, target)
        return OutputBudgetDecision(requested, allowed, reason)

    def apply(self, budget: TokenBudget, **signals: Any) -> TokenBudget:
        decision = self.constrain(budget, **signals)
        return TokenBudget(
            input_tokens=budget.input_tokens,
            output_tokens=decision.allowed_tokens,
            context_tokens=budget.context_tokens,
            reserved_tokens=min(budget.reserved_tokens, decision.allowed_tokens),
            reason=budget.reason + "; " + decision.reason,
        )
