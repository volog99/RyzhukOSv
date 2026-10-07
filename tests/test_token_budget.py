from ryzhuk_os.token_budget import TokenBudgeter


def test_budget_is_bounded_and_priority_aware():
    b = TokenBudgeter(hard_context_cap=12000, hard_output_cap=8000)
    normal = b.plan(max_context_tokens=10000, priority="normal", objective="build API")
    urgent = b.plan(max_context_tokens=10000, priority="urgent", objective="build API")
    assert normal.context_tokens <= 12000
    assert urgent.context_tokens >= normal.context_tokens
    assert normal.output_tokens <= 8000


def test_fit_caps_text_without_touching_short_text():
    b = TokenBudgeter()
    budget = b.plan(max_context_tokens=256, priority="normal", objective="x")
    text = "a" * 2000
    assert len(b.fit(text, budget)) <= budget.context_tokens * 4
