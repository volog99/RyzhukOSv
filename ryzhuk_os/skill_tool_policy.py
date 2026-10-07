"""Skill-to-tool and model-routing policy for agent execution.

Skills are declarative capabilities; they never grant permissions by themselves.
The execution layer resolves active skills, derives the narrow tool set already
declared by the agent, and chooses the smallest model capability that fits.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .agent_orchestrator import AgentSpec
from .model_routing import RouteRequest
from .skill_catalog import get_skill, resolve_skill_ids
from .work_orders import WorkOrder


SKILL_MODEL_ALIASES: tuple[tuple[str, str], ...] = (
    ("security-review", "security-adversarial"),
    ("code-review", "independent-review"),
    ("deep-research", "research-grounded"),
    ("img2threejs", "vision-design"),
    ("impeccable-ui", "vision-design"),
    ("ai-ml-engineering", "reasoning-premium"),
    ("mirofish-simulation", "simulation-reasoning"),
    ("prompt-engineering", "balanced-general"),
)


@dataclass(frozen=True)
class SkillExecutionPlan:
    active_skills: tuple[str, ...]
    authorized_tools: tuple[str, ...]
    model_alias: str
    reason: str


class SkillToolPolicy:
    """Resolves skills without allowing them to expand an agent's permissions."""

    def __init__(self, *, max_skills: int = 8, default_model_alias: str = "coding-strong") -> None:
        if max_skills < 1:
            raise ValueError("max_skills must be positive")
        if not default_model_alias.strip():
            raise ValueError("default_model_alias must not be empty")
        self.max_skills = max_skills
        self.default_model_alias = default_model_alias

    def resolve(self, *, agent: AgentSpec, order: WorkOrder, need: str = "") -> SkillExecutionPlan:
        active = resolve_skill_ids(
            agent_skills=agent.skills,
            work_order_text=f"{order.title} {order.objective} {need}",
            limit=self.max_skills,
        )
        for skill_id in active:
            get_skill(skill_id)

        # A skill can only use tools already granted to the role. Third-party
        # catalog entries never enlarge this set.
        authorized = tuple(dict.fromkeys(agent.tools))
        alias = self.default_model_alias
        reason = "default execution capability"
        active_set = set(active)
        for skill_id, candidate in SKILL_MODEL_ALIASES:
            if skill_id in active_set:
                alias = candidate
                reason = f"skill {skill_id} requires {candidate}"
                break

        return SkillExecutionPlan(active, authorized, alias, reason)

    @staticmethod
    def route_request(
        *,
        plan: SkillExecutionPlan,
        agent: AgentSpec,
        order: WorkOrder,
    ) -> RouteRequest:
        return RouteRequest(
            alias=plan.model_alias,
            role=agent.role,
            budget_usd=(
                Decimal(str(order.budget_usd))
                if order.budget_usd
                else None
            ),
            purpose="agent-execution",
        )


__all__ = ["SKILL_MODEL_ALIASES", "SkillExecutionPlan", "SkillToolPolicy"]
