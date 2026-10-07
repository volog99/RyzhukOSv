from decimal import Decimal

from ryzhuk_os.model_escalation import ResultReusePlanner


def test_reuse_plan_carries_existing_result_into_targeted_continuation():
    plan = ResultReusePlanner().plan(
        objective="finish report",
        result={"answer": "section A is complete", "draft": "section B is incomplete"},
        score=0.5,
        budget_remaining_usd=Decimal("0.50"),
        can_escalate=True,
    )
    assert plan.action == "reuse"
    assert "section A is complete" in plan.reusable_context
    assert "Do not regenerate correct parts" in plan.objective
    assert plan.estimated_saved_input_tokens > 0
