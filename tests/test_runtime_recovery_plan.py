from decimal import Decimal

from ryzhuk_os.model_escalation import ResultReusePlanner


def test_runtime_policy_reuses_partial_result():
    plan = ResultReusePlanner().plan(
        objective="complete objective",
        result={"answer": "usable part", "draft": "missing part"},
        score=0.5,
        budget_remaining_usd=Decimal("1"),
        can_escalate=True,
    )
    assert plan.action == "reuse"
    assert plan.reusable_context
    assert plan.estimated_saved_input_tokens > 0
