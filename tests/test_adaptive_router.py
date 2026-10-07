from ryzhuk_os.adaptive_router import AdaptiveRouter


def test_adaptive_router_prefers_code_capability():
    p = AdaptiveRouter().plan(
        objective="implement and test repository code", priority="normal"
    )
    assert p.alias == "coding-strong"
    assert p.estimated_output_tokens == 1200


def test_adaptive_router_escalates_security():
    p = AdaptiveRouter().plan(
        objective="security audit for vulnerabilities", priority="high"
    )
    assert p.alias == "security-adversarial"
    assert p.reason


def test_adaptive_router_defaults_to_economy():
    p = AdaptiveRouter().plan(objective="summarize the task", priority="low")
    assert p.alias == "economy-fast"
    assert p.estimated_output_tokens == 800
