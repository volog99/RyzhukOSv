"""Tests for the recovery savings report."""

from ryzhuk_os.recovery_metrics import RecoveryMetrics
from ryzhuk_os.recovery_savings_report import build_report


def test_report_keeps_estimated_savings_distinct_from_measured():
    metrics = RecoveryMetrics().after_reuse(120).after_reuse(80).after_escalation(0.03)
    report = build_report(metrics)
    assert report.reuse_rate == 2 / 3
    assert report.estimated_input_tokens_saved == 200
    assert report.estimated_input_tokens_avoided_per_reuse == 100
    assert report.measured_input_tokens_saved is None
    assert not report.has_measured_savings


def test_report_accepts_measured_usage_without_fabricating_it():
    metrics = RecoveryMetrics().after_reuse(100)
    report = build_report(
        metrics,
        measured_input_tokens_saved=76,
        measured_cost_usd_saved=0.004,
        successful_recoveries=1,
    )
    assert report.measured_input_tokens_saved == 76
    assert report.measured_cost_usd_saved == 0.004
    assert report.quality_success_rate == 1.0
    assert report.has_measured_savings


def test_empty_metrics_are_safe():
    report = build_report(RecoveryMetrics())
    assert report.reuse_rate == 0.0
    assert report.estimated_input_tokens_avoided_per_reuse == 0.0
