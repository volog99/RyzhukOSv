"""Read-only mission/team snapshot for the Control Tower UI."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class AgentView:
    agent_id: str
    role: str
    state: str
    model: str = ""
    provider: str = ""
    current_task: str = ""
    reason: str = ""


class ControlTower:
    def snapshot(
        self,
        mission_id: str,
        project_id: str,
        objective: str,
        state: str,
        agents: list[AgentView],
        *,
        events: int = 0,
        tokens: int = 0,
        cost: float = 0.0,
    ) -> dict[str, Any]:
        return {
            "mission_id": mission_id,
            "project_id": project_id,
            "objective": objective,
            "state": state,
            "active_agents": [asdict(agent) for agent in agents],
            "events": events,
            "estimated_tokens": tokens,
            "estimated_cost": cost,
        }
