from ryzhuk_os.recovery_metrics import RecoveryMetrics


def test_recovery_metrics_accumulate_reuse_and_escalation():
    m = RecoveryMetrics().after_reuse(120).after_escalation(0.03)
    assert m.attempts == 2
    assert m.reuse_attempts == 1
    assert m.escalation_attempts == 1
    assert m.estimated_saved_input_tokens == 120
    assert m.actual_cost_usd == 0.03
