from ryzhuk_os.output_budget_guard import OutputBudgetGuard
from ryzhuk_os.token_budget import TokenBudget


def budget(output=1200):
    return TokenBudget(500, output, 500, 180, "test")


def test_guard_never_raises_budget():
    guard = OutputBudgetGuard(minimum_tokens=128, hard_cap=2000)
    d = guard.constrain(budget(1200), remaining_work_fraction=1.0)
    assert d.allowed_tokens <= 1200


def test_guard_preserves_floor_for_nearly_finished_work():
    guard = OutputBudgetGuard(minimum_tokens=128, hard_cap=2000)
    d = guard.constrain(
        budget(1200),
        remaining_work_fraction=0.0,
        completion_confidence=1.0,
    )
    assert d.allowed_tokens == 600


def test_short_answer_uses_floor_without_exceeding_request():
    guard = OutputBudgetGuard(minimum_tokens=128, hard_cap=2000)
    d = guard.constrain(
        budget(1200),
        deterministic_short_answer=True,
    )
    assert d.allowed_tokens == 128


def test_apply_keeps_context_and_input_unchanged():
    guard = OutputBudgetGuard(minimum_tokens=128, hard_cap=2000)
    updated = guard.apply(
        budget(1200),
        remaining_work_fraction=0.0,
        completion_confidence=1.0,
    )
    assert updated.input_tokens == 500
    assert updated.context_tokens == 500
    assert updated.output_tokens == 600
    assert updated.reserved_tokens <= 600
