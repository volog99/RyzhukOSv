"""Runtime resolution for agent skills, tools and model capabilities.

This module is intentionally deterministic: skills never grant permissions by
themselves. A skill can recommend tools/model capabilities, but the AgentSpec
and the central permissions policy remain authoritative.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .agent_orchestrator import AgentSpec
from .skill_catalog import get_skill


@dataclass(frozen=True)
class SkillRuntimeSelection:
    skills: tuple[str, ...]
    tools: tuple[str, ...]
    model_alias: str
    reasons: tuple[str, ...]


_SKILL_TOOL_HINTS: dict[str, tuple[str, ...]] = {
    "playwright-e2e": ("playwright", "test-runner"),
    "img2threejs": ("repository", "terminal", "visual-validator"),
    "impeccable-ui": ("repository", "playwright", "visual-validator"),
    "code-review": ("repository", "static-analysis"),
    "test-writing": ("repository", "test-runner"),
    "debugging": ("repository", "terminal", "test-runner"),
    "security-review": ("repository", "security-scanner"),
    "dependency-audit": ("repository", "dependency-scanner"),
    "accessibility-review": ("repository", "playwright"),
    "deep-research": ("web-search", "repository-search"),
    "git-workflow": ("repository", "git"),
    "devops-ci": ("repository", "terminal", "ci"),
}

_SKILL_MODEL_ALIASES: dict[str, str] = {
    "img2threejs": "image-production",
    "impeccable-ui": "vision-design",
    "playwright-e2e": "coding-strong",
    "security-review": "security-adversarial",
    "deep-research": "research-grounded",
    "ai-ml-engineering": "reasoning-premium",
    "code-review": "coding-strong",
    "test-writing": "coding-light",
    "debugging": "coding-strong",
}


def resolve_runtime(
    *,
    agent: AgentSpec,
    skill_ids: tuple[str, ...],
    default_model_alias: str,
) -> SkillRuntimeSelection:
    """Resolve bounded skill/tool activation without expanding permissions.

    Unknown skills fail closed. Tool activation is the intersection of the
    skill's hints and tools explicitly granted to the agent.
    """
    selected: list[str] = []
    tools: list[str] = []
    reasons: list[str] = []
    alias = default_model_alias

    for skill_id in skill_ids:
        skill = get_skill(skill_id)
        selected.append(skill.skill_id)
        for tool in _SKILL_TOOL_HINTS.get(skill.skill_id, ()):
            if tool in agent.tools and tool not in tools:
                tools.append(tool)
        if skill.skill_id in _SKILL_MODEL_ALIASES:
            candidate = _SKILL_MODEL_ALIASES[skill.skill_id]
            if alias == default_model_alias:
                alias = candidate
                reasons.append(f"{skill.skill_id} -> {candidate}")

    return SkillRuntimeSelection(
        skills=tuple(selected),
        tools=tuple(tools),
        model_alias=alias,
        reasons=tuple(reasons),
    )


__all__ = ["SkillRuntimeSelection", "resolve_runtime"]
