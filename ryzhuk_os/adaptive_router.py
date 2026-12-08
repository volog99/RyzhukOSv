"""Deterministic adaptive model-routing policy.

It selects a capability alias from task signals before CostModelRouter applies
catalog, availability, price and Governor constraints. It never bypasses the
existing router or approval policy.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AdaptiveRoutePlan:
    alias: str
    priority: str
    estimated_output_tokens: int
    reason: str


class AdaptiveRouter:
    def plan(
        self,
        *,
        objective: str,
        priority: str = "normal",
        context_tokens: int = 1000,
        role: str = "worker",
        preferred_alias: str = "",
    ) -> AdaptiveRoutePlan:
        text = objective.lower()
        if preferred_alias:
            alias = preferred_alias
            reason = "explicit capability requested"
        elif any(k in text for k in ("security", "vulnerability", "audit", "threat", "attack")):
            alias = "security-adversarial"
            reason = "security-sensitive objective"
        elif any(
            k in text
            for k in (
                "architecture",
                "design system",
                "tradeoff",
                "research",
                "strategy",
                "analyze deeply",
            )
        ):
            alias = "reasoning-premium"
            reason = "high-complexity reasoning signal"
        elif any(
            k in text
            for k in (
                "code",
                "coding",
                "implement",
                "refactor",
                "bug",
                "test",
                "repository",
                "program",
            )
        ):
            alias = "coding-strong"
            reason = "software-engineering objective"
        elif any(k in text for k in ("image", "visual", "ui", "design", "screenshot")):
            alias = "vision-design"
            reason = "visual/design objective"
        elif any(k in text for k in ("research", "source", "compare", "investigate")):
            alias = "research-grounded"
            reason = "research signal"
        elif priority in {"high", "urgent"}:
            alias = "balanced-general"
            reason = "elevated priority"
        else:
            alias = "economy-fast"
            reason = "default cost-efficient route"
        output = (
            800
            if priority == "low"
            else 1200
            if priority == "normal"
            else 1800
            if priority == "high"
            else 2400
        )
        if context_tokens > 8000:
            output = min(4000, output + 400)
        return AdaptiveRoutePlan(alias, priority, output, reason)
