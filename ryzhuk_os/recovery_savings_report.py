"""Cost/quality report for reuse-first recovery metrics.

This module is deliberately read-only: it consumes existing RecoveryMetrics and
never invents token or cost savings. Estimated savings remain explicitly
estimated; measured savings require caller-supplied baseline/actual usage.
"""

from __future__ import annotations

from dataclasses import dataclass

from .recovery_metrics import RecoveryMetrics


@dataclass(frozen=True)
class RecoverySavingsReport:
    attempts: int
    reuse_attempts: int
    escalation_attempts: int
    reuse_rate: float
    estimated_input_tokens_saved: int
    estimated_input_tokens_avoided_per_reuse: float
    actual_cost_usd: float
    measured_input_tokens_saved: int | None = None
    measured_cost_usd_saved: float | None = None
    quality_success_rate: float | None = None

    @property
    def has_measured_savings(self) -> bool:
        return (
            self.measured_input_tokens_saved is not None
            or self.measured_cost_usd_saved is not None
        )


def build_report(
    metrics: RecoveryMetrics,
    *,
    measured_input_tokens_saved: int | None = None,
    measured_cost_usd_saved: float | None = None,
    successful_recoveries: int | None = None,
) -> RecoverySavingsReport:
    attempts = max(0, metrics.attempts)
    reuse = max(0, metrics.reuse_attempts)
    rate = reuse / attempts if attempts else 0.0
    quality_rate = None
    if successful_recoveries is not None:
        successful = max(0, successful_recoveries)
        quality_rate = successful / attempts if attempts else 0.0
    per_reuse = metrics.estimated_saved_input_tokens / reuse if reuse else 0.0
    return RecoverySavingsReport(
        attempts=attempts,
        reuse_attempts=reuse,
        escalation_attempts=max(0, metrics.escalation_attempts),
        reuse_rate=rate,
        estimated_input_tokens_saved=max(0, metrics.estimated_saved_input_tokens),
        estimated_input_tokens_avoided_per_reuse=per_reuse,
        actual_cost_usd=max(0.0, metrics.actual_cost_usd),
        measured_input_tokens_saved=(
            None
            if measured_input_tokens_saved is None
            else max(0, measured_input_tokens_saved)
        ),
        measured_cost_usd_saved=(
            None
            if measured_cost_usd_saved is None
            else max(0.0, measured_cost_usd_saved)
        ),
        quality_success_rate=quality_rate,
    )
