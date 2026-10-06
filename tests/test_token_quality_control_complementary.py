from ryzhuk_os.quality_gate import (
    GateDecision,
    QualityEvidence,
    QualityGateRequest,
    evaluate,
)
from ryzhuk_os.retry_policy import FailureKind, NoProgressGuard, decide_retry
from ryzhuk_os.structured_output import validate


def test_quality_gate_rejects_unauthorized_output():
    result = evaluate(
        QualityGateRequest(
            evidence=QualityEvidence(authorization_ok=False),
        )
    )
    assert result.decision is GateDecision.REJECT


def test_quality_gate_requires_verification_for_money():
    evidence = QualityEvidence(
        schema_valid=True,
        authorization_ok=True,
        evidence_present=True,
    )
    result = evaluate(
        QualityGateRequest(
            risk="high",
            monetary=True,
            evidence=evidence,
        )
    )
    assert result.decision is GateDecision.VERIFY


def test_structured_output_rejects_invalid_shape():
    result = validate(
        {"action": "delete"},
        {
            "type": "object",
            "required": ["action", "target"],
            "properties": {
                "action": {"type": "string"},
                "target": {"type": "string"},
            },
        },
    )
    assert not result.valid
    assert result.errors


def test_retry_stops_after_budget():
    result = decide_retry("timeout", attempt=2, max_retries=2)
    assert not result.retry
    assert result.kind is FailureKind.TRANSIENT


def test_retry_does_not_repeat_identical_state():
    result = decide_retry(
        "timeout",
        attempt=0,
        max_retries=2,
        state_changed=False,
    )
    assert not result.retry
    assert result.kind is FailureKind.NO_PROGRESS


def test_no_progress_guard_allows_progress_then_stops_repeats():
    guard = NoProgressGuard(max_repeats=2)
    assert guard.observe({"step": 1})
    assert guard.observe({"step": 1})
    assert not guard.observe({"step": 1})
    assert guard.observe({"step": 2})
