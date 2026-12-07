"""Curated agent-skill catalog and role routing for Ryzhuk OS.

External skills are treated as references/adapters, not blindly vendored code.
The runtime loads only the skills selected for the current Work Order.

Sources verified during the 2026-10-07 research pass:
- img2threejs: Apache-2.0, procedural image-to-Three.js workflow.
- Microsoft Playwright CLI skills: browser automation, testing, tracing,
  sessions, storage state and test generation.
- Impeccable: Apache-2.0 design skill with deterministic UI detectors.
- Awesome Agent Skills: portable review, testing, cleanup, dependency and
  engineering workflows.
- secdoc AI-Agent-Skills: security, threat modeling and AI/ML architecture.
- Nikoxkx Agent Skills: broad catalog spanning web, DevOps, AI/ML, security,
  code quality, data and project management.

Third-party skill content is not copied into prompts by default. The catalog
stores provenance and activation conditions so a future installer can perform
license/security checks before materializing a skill.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class SkillKind(str, Enum):
    INTERNAL = "internal"
    EXTERNAL = "external"
    TOOL = "tool"


@dataclass(frozen=True)
class SkillDefinition:
    skill_id: str
    name: str
    kind: SkillKind
    capabilities: tuple[str, ...]
    activation_triggers: tuple[str, ...]
    source: str = ""
    license: str = ""
    notes: str = ""


SKILL_CATALOG = (
    SkillDefinition(
        "mirofish-simulation",
        "MiroFish swarm scenario simulation",
        SkillKind.EXTERNAL,
        (
            "scenario-simulation",
            "multi-agent-simulation",
            "prediction",
            "social-simulation",
            "what-if-analysis",
        ),
        ("scenario simulation", "what if", "swarm simulation", "forecast scenario", "MiroFish"),
        "https://github.com/xion516/MiroFish",
        "AGPL-3.0",
        "Use through the Ryzhuk OS API adapter; do not vendor MiroFish code.",
    ),
    SkillDefinition(
        "img2threejs",
        "Image to procedural Three.js",
        SkillKind.EXTERNAL,
        ("vision", "3d", "threejs", "procedural-modeling", "visual-validation"),
        ("reference image", "3d model", "three.js", "procedural geometry"),
        "https://github.com/img2threejs/img2threejs",
        "Apache-2.0",
        "Load only for image-to-3D or visual reconstruction work.",
    ),
    SkillDefinition(
        "playwright-e2e",
        "Playwright browser automation and E2E",
        SkillKind.EXTERNAL,
        ("browser", "e2e", "smoke-testing", "tracing", "web-debugging"),
        ("browser", "e2e", "web flow", "UI test", "trace"),
        "https://github.com/microsoft/playwright.dev",
        "",
        "Use official Playwright CLI skills; provider-specific installation stays external.",
    ),
    SkillDefinition(
        "impeccable-ui",
        "Impeccable frontend design review",
        SkillKind.EXTERNAL,
        ("frontend-design", "ux", "accessibility", "visual-audit"),
        ("frontend", "dashboard", "UI", "UX", "design system"),
        "https://github.com/pbakaus/impeccable",
        "Apache-2.0",
        "Use for UI shape, audit, polish, responsive and interaction quality.",
    ),
    SkillDefinition(
        "task-execution",
        "Task execution",
        SkillKind.INTERNAL,
        ("execution", "implementation", "work-orders"),
        ("implement", "execute", "apply"),
        notes="Execute only the assigned Work Order within granted tools.",
    ),
    SkillDefinition(
        "code-standards",
        "Code standards and style",
        SkillKind.INTERNAL,
        ("lint", "formatting", "maintainability"),
        ("style", "lint", "format"),
        notes="Repository-local standards are authoritative.",
    ),
    SkillDefinition(
        "quality-gates",
        "Quality gate orchestration",
        SkillKind.INTERNAL,
        ("quality", "acceptance", "verification"),
        ("quality gate", "acceptance", "verify"),
        notes="Combines tests, review and acceptance evidence.",
    ),
    SkillDefinition(
        "repository-research",
        "Repository research",
        SkillKind.INTERNAL,
        ("repository", "code-search", "provenance"),
        ("repository", "codebase", "source tree"),
        notes="Search before editing and preserve provenance.",
    ),
    SkillDefinition(
        "source-validation",
        "Source validation",
        SkillKind.INTERNAL,
        ("source-validation", "provenance", "evidence"),
        ("source", "citation", "provenance"),
        notes="Prefer primary sources and record evidence.",
    ),
    SkillDefinition(
        "api-design",
        "API and interface design",
        SkillKind.INTERNAL,
        ("api", "interfaces", "contracts"),
        ("API", "endpoint", "contract"),
        notes="Keep contracts explicit and backward compatible.",
    ),
    SkillDefinition(
        "task-decomposition",
        "Task planning and decomposition",
        SkillKind.INTERNAL,
        ("planning", "work-orders", "dependencies", "acceptance-criteria"),
        ("new mission", "complex task", "decompose", "plan"),
        notes="Maps to Work Orders, Graph Engineering and Dynamic Workflow.",
    ),
    SkillDefinition(
        "context-engineering",
        "Context minimization and progressive disclosure",
        SkillKind.INTERNAL,
        ("context-budgeting", "retrieval", "deduplication", "resume"),
        ("context", "resume", "long-running", "token budget"),
        notes="Use Context Broker, cache, artifacts and compact checkpoints.",
    ),
    SkillDefinition(
        "graph-engineering",
        "Dependency DAG engineering",
        SkillKind.INTERNAL,
        ("dag", "critical-path", "impact-analysis", "parallelism"),
        ("dependencies", "critical path", "parallel", "impact"),
        notes="Work Orders remain the source of truth.",
    ),
    SkillDefinition(
        "dynamic-workflow",
        "Runtime workflow adaptation",
        SkillKind.INTERNAL,
        ("branching", "retry", "review-gates", "replanning"),
        ("retry", "branch", "review", "blocked", "replan"),
        notes="Agents emit signals; workflow applies bounded graph mutations.",
    ),
    SkillDefinition(
        "prompt-engineering",
        "Advanced prompt architecture",
        SkillKind.INTERNAL,
        ("prompt-design", "constraints", "output-contract", "prompt-evaluation"),
        ("prompt", "agent instructions", "model routing"),
        notes="Owned by Prompt Architect; deterministic contract first.",
    ),
    SkillDefinition(
        "code-review",
        "Multi-axis code review",
        SkillKind.EXTERNAL,
        ("correctness", "security", "maintainability", "performance"),
        ("review", "PR", "merge", "diff"),
        "https://github.com/khasky/awesome-agent-skills",
        "",
        "Adopt workflow concepts; verify third-party content before installation.",
    ),
    SkillDefinition(
        "test-writing",
        "Behavior-first test design",
        SkillKind.EXTERNAL,
        ("unit-tests", "regression", "property-testing", "coverage"),
        ("test", "regression", "fixture"),
        "https://github.com/khasky/awesome-agent-skills",
        "",
        "Prefer tests that prove failure before claiming the fix works.",
    ),
    SkillDefinition(
        "debugging",
        "Reproduce-localize-fix-guard debugging",
        SkillKind.EXTERNAL,
        ("triage", "reproduction", "error-recovery"),
        ("bug", "failure", "exception", "unexpected behavior"),
        "https://github.com/rackliu/sdd-agent-skills",
        "",
        "Use stop-the-line and evidence-first diagnosis.",
    ),
    SkillDefinition(
        "security-review",
        "Application security and hardening",
        SkillKind.EXTERNAL,
        ("owasp", "threat-modeling", "secrets", "supply-chain"),
        ("security", "auth", "secret", "vulnerability"),
        "https://github.com/secdoc/AI-Agent-Skills",
        "",
        "Threat model before remediation; verify reachable attack paths.",
    ),
    SkillDefinition(
        "dependency-audit",
        "Dependency and supply-chain audit",
        SkillKind.EXTERNAL,
        ("dependencies", "licenses", "vulnerabilities", "abandonment"),
        ("dependency", "upgrade", "license", "CVE"),
        "https://github.com/khasky/awesome-agent-skills",
        "",
        "Separate reachability, license and maintenance risk.",
    ),
    SkillDefinition(
        "accessibility-review",
        "Accessible UI verification",
        SkillKind.EXTERNAL,
        ("wcag", "keyboard", "focus", "contrast", "screen-reader"),
        ("accessibility", "WCAG", "a11y"),
        "https://github.com/arjunprabhulal/agent-skills",
        "",
        "Run when user-facing interfaces change.",
    ),
    SkillDefinition(
        "application-architecture",
        "Production architecture and boundaries",
        SkillKind.EXTERNAL,
        ("architecture", "interfaces", "modularity", "scalability"),
        ("architecture", "boundary", "interface", "service"),
        "https://github.com/secdoc/AI-Agent-Skills",
        "",
        "Use stack-neutral architectural reasoning.",
    ),
    SkillDefinition(
        "deep-research",
        "Multi-source research and synthesis",
        SkillKind.EXTERNAL,
        ("research", "source-validation", "comparison"),
        ("research", "compare", "investigate"),
        "https://github.com/Firzus/agent-skills",
        "",
        "Prefer primary/authoritative sources and record provenance.",
    ),
    SkillDefinition(
        "ai-ml-engineering",
        "AI/ML and LLM engineering",
        SkillKind.EXTERNAL,
        ("llm", "agents", "evaluation", "mlops", "ai-security"),
        ("LLM", "AI", "model", "embedding", "evaluation"),
        "https://github.com/secdoc/AI-Agent-Skills",
        "",
        "Use for model evaluation, routing, agent design and AI security.",
    ),
    SkillDefinition(
        "git-workflow",
        "Safe repository delivery",
        SkillKind.EXTERNAL,
        ("branches", "commits", "PR", "merge", "release"),
        ("git", "branch", "PR", "merge"),
        "https://github.com/JazzaAI/agent-skills",
        "",
        "Keep isolated work and merge accepted results into the main line.",
    ),
    SkillDefinition(
        "devops-ci",
        "CI/CD and operational delivery",
        SkillKind.EXTERNAL,
        ("ci", "cd", "containers", "deployment", "observability"),
        ("CI", "CD", "deploy", "Docker", "pipeline"),
        "https://github.com/JazzaAI/agent-skills",
        "",
        "Use only when delivery/operations are in scope.",
    ),
)


def get_skill(skill_id: str) -> SkillDefinition:
    for skill in SKILL_CATALOG:
        if skill.skill_id == skill_id:
            return skill
    raise KeyError(f"unknown skill: {skill_id}")


def skills_for_capabilities(
    capabilities: tuple[str, ...],
    *,
    limit: int = 8,
) -> tuple[SkillDefinition, ...]:
    required = set(capabilities)
    ranked = sorted(
        SKILL_CATALOG,
        key=lambda skill: (
            -len(required & set(skill.capabilities)),
            skill.skill_id,
        ),
    )
    return tuple(skill for skill in ranked if required & set(skill.capabilities))[:limit]


def resolve_skill_ids(
    *,
    agent_skills: tuple[str, ...],
    work_order_text: str,
    limit: int = 8,
) -> tuple[str, ...]:
    """Resolve role skills plus trigger-matched conditional skills.

    Matching is intentionally deterministic and bounded. Unknown skill IDs are
    rejected so a Work Order cannot silently request an unregistered skill.
    """
    text = work_order_text.casefold()
    selected: list[str] = []
    for skill_id in agent_skills:
        get_skill(skill_id)
        selected.append(skill_id)
    for skill in SKILL_CATALOG:
        if skill.skill_id in selected:
            continue
        if any(
            re.search(r"(?<!\w)" + re.escape(trigger.casefold()) + r"(?!\w)", text)
            for trigger in skill.activation_triggers
        ):
            selected.append(skill.skill_id)
        if len(selected) >= limit:
            break
    return tuple(selected[:limit])


__all__ = [
    "SKILL_CATALOG",
    "SkillDefinition",
    "SkillKind",
    "get_skill",
    "skills_for_capabilities",
    "resolve_skill_ids",
]
