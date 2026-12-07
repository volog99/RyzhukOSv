"""Tests for role skill assignments and the curated skill catalog."""

from ryzhuk_os.agent_orchestrator import DEFAULT_AGENT_SPECS
from ryzhuk_os.skill_catalog import SKILL_CATALOG, get_skill, skills_for_capabilities


def test_default_roles_have_skills_and_tools() -> None:
    assert all(spec.skills for spec in DEFAULT_AGENT_SPECS)
    assert all(spec.tools for spec in DEFAULT_AGENT_SPECS)


def test_requested_specialist_skills_are_catalogued() -> None:
    catalog_ids = {skill.skill_id for skill in SKILL_CATALOG}
    expected = {
        "img2threejs",
        "playwright-e2e",
        "impeccable-ui",
        "task-decomposition",
        "context-engineering",
        "graph-engineering",
        "dynamic-workflow",
        "prompt-engineering",
        "code-review",
        "test-writing",
        "security-review",
        "debugging",
        "ai-ml-engineering",
    }
    assert expected <= catalog_ids


def test_skill_lookup_and_capability_routing_are_deterministic() -> None:
    assert get_skill("img2threejs").license == "Apache-2.0"
    first = tuple(skill.skill_id for skill in skills_for_capabilities(("browser", "e2e")))
    second = tuple(skill.skill_id for skill in skills_for_capabilities(("browser", "e2e")))
    assert first == second
    assert "playwright-e2e" in first


def test_skill_catalog_does_not_require_vendoring() -> None:
    assert all(skill.source or skill.kind.value == "internal" for skill in SKILL_CATALOG)


def test_conditional_skill_resolution_is_bounded() -> None:
    from ryzhuk_os.skill_catalog import resolve_skill_ids

    skills = resolve_skill_ids(
        agent_skills=("task-execution",),
        work_order_text="Build a browser E2E UI flow with Playwright and accessibility checks.",
        limit=4,
    )
    assert "task-execution" in skills
    assert "playwright-e2e" in skills
    assert len(skills) <= 4


def test_ui_trigger_does_not_match_build_substring():
    from ryzhuk_os.skill_catalog import resolve_skill_ids

    assert "impeccable-ui" not in resolve_skill_ids(
        agent_skills=("task-execution",), work_order_text="Build a feature"
    )
    assert "impeccable-ui" in resolve_skill_ids(
        agent_skills=("task-execution",), work_order_text="Build a UI"
    )
