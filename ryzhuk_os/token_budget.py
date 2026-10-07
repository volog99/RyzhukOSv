"""Token and context budgeting for governed agent execution."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TokenBudget:
    input_tokens: int
    output_tokens: int
    context_tokens: int
    reserved_tokens: int
    reason: str


class TokenBudgeter:
    """Calculates a bounded context/output budget from task size and priority."""

    def __init__(
        self, *, hard_context_cap: int = 12000, hard_output_cap: int = 8000
    ) -> None:
        if hard_context_cap < 256 or hard_output_cap < 128:
            raise ValueError("token caps are too small")
        self.hard_context_cap = hard_context_cap
        self.hard_output_cap = hard_output_cap

    def plan(
        self,
        *,
        max_context_tokens: int,
        priority: str = "normal",
        objective: str = "",
        estimated_output_tokens: int = 400,
    ) -> TokenBudget:
        requested = max_context_tokens or 1000
        priority_factor = {"low": 0.65, "normal": 1.0, "high": 1.25, "urgent": 1.5}.get(
            priority
        )
        if priority_factor is None:
            raise ValueError("unknown priority: " + priority)
        objective_tokens = max(1, (len(objective) + 3) // 4)
        context = min(
            self.hard_context_cap,
            max(
                256, int(min(requested, 4000 + objective_tokens * 4) * priority_factor)
            ),
        )
        output = min(
            self.hard_output_cap,
            max(128, int(estimated_output_tokens * priority_factor)),
        )
        reserved = min(self.hard_output_cap, max(128, int(output * 0.15)))
        return TokenBudget(
            context,
            output,
            context,
            reserved,
            "bounded by work-order cap, priority and objective size",
        )

    def fit(self, text: str, budget: TokenBudget) -> str:
        max_chars = budget.context_tokens * 4
        return text if len(text) <= max_chars else text[:max_chars]
