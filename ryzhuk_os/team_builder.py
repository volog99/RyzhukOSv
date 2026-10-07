"""Dynamic team construction from objective and risk."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RoleRequirement:
    role: str
    capability: str
    required: bool
    reason: str


@dataclass(frozen=True)
class TeamPlan:
    mission_id: str
    requirements: tuple[RoleRequirement, ...]
    max_active: int = 0


class DynamicTeamBuilder:
    KEYWORDS = {
        "frontend": ("frontend", "ui", "ux", "css", "react"),
        "backend": ("backend", "api", "endpoint", "database", "db", "server"),
        "qa": ("test", "bug", "regression", "quality", "verifica"),
        "security": ("security", "sicurezza", "auth", "permission", "segreto"),
        "devops": ("deploy", "docker", "ci", "cd", "infrastruttura"),
        "data": ("data", "dataset", "sql", "analytics"),
        "ai": ("ai", "model", "llm", "prompt", "agent", "embedding"),
    }

    def build(
        self, mission_id: str, objective: str, *, risk: str = "low", max_active: int = 0
    ) -> TeamPlan:
        text = objective.lower()
        found = []
        for role, words in self.KEYWORDS.items():
            if any(word in text for word in words):
                found.append(
                    RoleRequirement(role, role, True, "objective matches " + role)
                )
        if not found:
            found = [
                RoleRequirement(
                    "lead-engineer", "implementation", True, "general implementation"
                )
            ]
        if risk in {"high", "critical"} and not any(
            item.role == "security" for item in found
        ):
            found.append(
                RoleRequirement(
                    "security", "security-review", True, "risk requires security review"
                )
            )
        if risk in {"medium", "high", "critical"} and not any(
            item.role == "qa" for item in found
        ):
            found.append(
                RoleRequirement(
                    "qa", "verification", True, "risk requires independent verification"
                )
            )
        return TeamPlan(mission_id, tuple(found), max_active)
