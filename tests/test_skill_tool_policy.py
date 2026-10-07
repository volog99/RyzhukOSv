"""Tests for skill, tool and model routing policy."""

from ryzhuk_os.agent_orchestrator import DEFAULT_AGENT_SPECS
from ryzhuk_os.skill_tool_policy import SkillToolPolicy
from ryzhuk_os.work_orders import WorkOrder


def _order(text: str) -> WorkOrder:
    return WorkOrder(
        id="wo-test",
        title=text,
        objective=text,
        project_id="ryzhuk-os",
        max_context_tokens=4000,
    )


def test_skills_never_expand_agent_tools() -> None:
    agent = next(item for item in DEFAULT_AGENT_SPECS if item.agent_id == "code-specialist")
    plan = SkillToolPolicy().resolve(
        agent=agent,
        order=_order("Build browser E2E tests with Playwright."),
    )
    assert "playwright-e2e" in plan.active_skills
    assert plan.authorized_tools == agent.tools


def test_security_skill_selects_security_routing() -> None:
    agent = next(item for item in DEFAULT_AGENT_SPECS if item.agent_id == "review-specialist")
    plan = SkillToolPolicy().resolve(
        agent=agent,
        order=_order("Perform a security review of the authentication flow."),
    )
    assert "security-review" in plan.active_skills
    assert plan.model_alias == "security-adversarial"


def test_visual_skills_select_vision_capability() -> None:
    agent = next(item for item in DEFAULT_AGENT_SPECS if item.agent_id == "architecture-specialist")
    plan = SkillToolPolicy().resolve(
        agent=agent,
        order=_order("Create a three.js model from a reference image."),
    )
    assert "img2threejs" in plan.active_skills
    assert plan.model_alias == "vision-design"
