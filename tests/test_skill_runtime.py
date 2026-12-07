"""Tests for skill/tool/model runtime resolution."""

from ryzhuk_os.agent_orchestrator import AgentSpec
from ryzhuk_os.skill_runtime import resolve_runtime


def _agent() -> AgentSpec:
    return AgentSpec(
        agent_id="tester",
        role="Code Specialist",
        capabilities=("coding", "testing"),
        skills=("test-writing", "playwright-e2e"),
        tools=("repository", "test-runner", "playwright"),
    )


def test_skill_tools_are_intersected_with_agent_grants() -> None:
    selected = resolve_runtime(
        agent=_agent(),
        skill_ids=("test-writing", "playwright-e2e"),
        default_model_alias="balanced-general",
    )
    assert selected.skills == ("test-writing", "playwright-e2e")
    assert selected.tools == ("repository", "test-runner", "playwright")


def test_skill_cannot_grant_unassigned_tool() -> None:
    agent = AgentSpec(
        agent_id="tester",
        role="Code Specialist",
        capabilities=("testing",),
        skills=("playwright-e2e",),
        tools=("repository",),
    )
    selected = resolve_runtime(
        agent=agent,
        skill_ids=("playwright-e2e",),
        default_model_alias="balanced-general",
    )
    assert selected.tools == ()


def test_specialist_skill_selects_model_alias() -> None:
    selected = resolve_runtime(
        agent=_agent(),
        skill_ids=("playwright-e2e",),
        default_model_alias="balanced-general",
    )
    assert selected.model_alias == "coding-strong"


def test_unknown_skill_fails_closed() -> None:
    try:
        resolve_runtime(
            agent=_agent(),
            skill_ids=("not-registered",),
            default_model_alias="balanced-general",
        )
    except KeyError:
        return
    raise AssertionError("unknown skills must be rejected")
