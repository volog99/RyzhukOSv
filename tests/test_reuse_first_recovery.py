from decimal import Decimal

from ryzhuk_os.model_escalation import ModelEscalationController, ResultReusePlanner


def test_partial_result_is_reused_before_escalation():
    plan = ResultReusePlanner().plan(
        objective="finish task",
        result={"answer": "correct section", "draft": "missing section"},
        score=0.55,
        budget_remaining_usd=Decimal("1"),
        can_escalate=True,
    )
    assert plan.action == "reuse"
    assert "Do not regenerate correct parts" in plan.objective
    assert plan.estimated_saved_input_tokens > 0


def test_security_failure_never_escalates():
    plan = ModelEscalationController().decide(
        objective="task",
        result={"answer": "x"},
        score=0.2,
        budget_remaining_usd=Decimal("1"),
        governor_decision="allow",
        failure_class="security",
    )
    assert plan.action == "stop"


def test_escalation_is_capped():
    plan = ModelEscalationController(max_escalations=1).decide(
        objective="task",
        result={},
        score=0.2,
        escalation_count=1,
        budget_remaining_usd=Decimal("1"),
        governor_decision="allow",
    )
    assert plan.action == "stop"
