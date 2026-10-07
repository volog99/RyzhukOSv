"""Metrics for reuse-first recovery and governed model escalation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RecoveryMetrics:
    attempts: int = 0
    reuse_attempts: int = 0
    escalation_attempts: int = 0
    estimated_saved_input_tokens: int = 0
    estimated_regenerated_input_tokens: int = 0
    actual_cost_usd: float = 0.0

    def after_reuse(self, saved_tokens: int) -> "RecoveryMetrics":
        return RecoveryMetrics(
            attempts=self.attempts + 1,
            reuse_attempts=self.reuse_attempts + 1,
            escalation_attempts=self.escalation_attempts,
            estimated_saved_input_tokens=self.estimated_saved_input_tokens
            + max(0, saved_tokens),
            estimated_regenerated_input_tokens=self.estimated_regenerated_input_tokens,
            actual_cost_usd=self.actual_cost_usd,
        )

    def after_escalation(self, cost_usd: float = 0.0) -> "RecoveryMetrics":
        return RecoveryMetrics(
            attempts=self.attempts + 1,
            reuse_attempts=self.reuse_attempts,
            escalation_attempts=self.escalation_attempts + 1,
            estimated_saved_input_tokens=self.estimated_saved_input_tokens,
            estimated_regenerated_input_tokens=self.estimated_regenerated_input_tokens,
            actual_cost_usd=self.actual_cost_usd + max(0.0, cost_usd),
        )
