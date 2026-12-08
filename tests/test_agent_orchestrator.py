from ryzhuk_os.agent_orchestrator import (
    AgentLifecycleManager,
    AgentSpec,
    AgentState,
    ContextBudgetPolicy,
    PromptArchitect,
    PromptPackage,
    TeamBuilder,
)


def test_prompt_architect_builds_compact_contract():
    spec = AgentSpec(
        "code",
        "Code Specialist",
        ("coding",),
        preferred_context_tokens=1000,
        max_context_tokens=3000,
    )
    from ryzhuk_os.work_orders import WorkOrder

    order = WorkOrder(
        id="wo_test",
        title="Implement feature",
        objective="Implement the parser",
        project_id="p",
        acceptance_criteria=("tests pass",),
        max_context_tokens=2000,
    )
    package = PromptArchitect().build(
        agent=spec,
        order=order,
        context="Only the parser module is relevant.",
        context_refs=("repo://parser",),
    )
    quality = PromptArchitect().critique(package)
    assert isinstance(package, PromptPackage)
    assert quality.score > 0.8
    assert "Implement the parser" in package.text
    assert package.context_refs == ("repo://parser",)


def test_context_budget_never_exceeds_agent_or_order_cap():
    spec = AgentSpec("a", "A", ("x",), preferred_context_tokens=2000, max_context_tokens=5000)
    from ryzhuk_os.work_orders import WorkOrder

    order = WorkOrder(id="wo", title="t", objective="o", project_id="p", max_context_tokens=3000)
    policy = ContextBudgetPolicy()
    assert policy.allocate(agent=spec, order=order, requested_tokens=9000) == 3000
    assert policy.escalation(2000, 3000, confidence=0.2) == 3000


def test_lifecycle_keeps_unused_agents_dormant():
    spec = AgentSpec("a", "A", ("x",), max_parallel_tasks=1)
    manager = AgentLifecycleManager((spec,))
    assert manager.dormant() == ("a",)
    manager.activate("a", "wo")
    assert manager.states["a"] is AgentState.WORKING
    manager.deactivate("a", "wo")
    assert manager.states["a"] is AgentState.DORMANT


def test_team_builder_selects_smallest_covering_team():
    specs = (
        AgentSpec("a", "A", ("coding", "testing")),
        AgentSpec("b", "B", ("research",)),
        AgentSpec("c", "C", ("security",)),
        AgentSpec("d", "D", ("coding", "research", "security")),
    )
    selected = TeamBuilder(specs).select(("coding", "research", "security"))
    assert tuple(s.agent_id for s in selected) == ("d",)
