from ryzhuk_os.quality_gate import GateDecision, QualityEvidence, evaluate
from ryzhuk_os.retry_policy import FailureKind, NoProgressGuard, decide_retry
from ryzhuk_os.structured_output import validate
from ryzhuk_os.tool_result_cache import ToolResultCache


def test_quality_gate_rejects_unauthorized_output():
    result = evaluate(score=0.95, evidence=QualityEvidence(authorized=False))
    assert result.decision is GateDecision.REJECT


def test_quality_gate_requires_verification_for_money():
    result = evaluate(score=0.95, risk_level="monetary", evidence=QualityEvidence())
    assert result.decision is GateDecision.ESCALATE


def test_structured_output_rejects_invalid_shape():
    result = validate(
        {"action": "delete"},
        {
            "type": "object",
            "required": ["action", "target"],
            "properties": {"action": {"type": "string"}, "target": {"type": "string"}},
        },
    )
    assert not result.valid
    assert result.errors


def test_retry_stops_after_budget():
    result = decide_retry("timeout", attempt=2, max_retries=2)
    assert not result.retry
    assert result.kind is FailureKind.TRANSIENT


def test_retry_does_not_repeat_identical_state():
    result = decide_retry("timeout", attempt=0, max_retries=2, state_changed=False)
    assert not result.retry
    assert result.kind is FailureKind.NO_PROGRESS


def test_no_progress_guard_allows_progress_then_stops_repeats():
    guard = NoProgressGuard(max_repeats=2)
    assert guard.observe({"step": 1})
    assert guard.observe({"step": 1})
    assert not guard.observe({"step": 1})
    assert guard.observe({"step": 2})


def test_tool_result_cache_reuses_versioned_result():
    cache = ToolResultCache()
    calls = []

    def producer():
        calls.append(1)
        return {"value": 42}

    first, hit1 = cache.get_or_call(
        tool="catalog", arguments={"q": "x"}, source_version="v1", producer=producer
    )
    second, hit2 = cache.get_or_call(
        tool="catalog", arguments={"q": "x"}, source_version="v1", producer=producer
    )
    assert first == second == {"value": 42}
    assert not hit1 and hit2
    assert len(calls) == 1
