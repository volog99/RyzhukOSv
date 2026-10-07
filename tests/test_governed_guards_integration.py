from decimal import Decimal

from ryzhuk_os.output_budget_guard import OutputBudgetGuard
from ryzhuk_os.token_budget import TokenBudget


def test_runtime_routing_budget_guard_is_bounded():
    guard = OutputBudgetGuard(minimum_tokens=128, hard_cap=8000)
    budget = TokenBudget(1000, 1800, 1000, 270, "test")
    assert (
        guard.constrain(
            budget, remaining_work_fraction=0.0, completion_confidence=1.0
        ).allowed_tokens
        == 900
    )
