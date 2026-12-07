"""Single-interlocutor Lead Agent orchestration layer.

This composes the existing Mission, WorkOrder, AgentMessageBus, ContextBroker
and Model Router rather than creating a second chat or protocol.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .agent_lifecycle import OrchestratedAgentLifecycle, OrchestrationState
from .context_policy import ContextPolicy
from .control_tower import AgentView, ControlTower
from .quality_cost_optimizer import QualityCostOptimizer
from .team_builder import DynamicTeamBuilder


@dataclass(frozen=True)
class LeadMission:
    mission_id: str
    project_id: str
    objective: str
    risk: str = "low"
    required_quality: float = 0.8
    active_roles: tuple[str, ...] = ()
    state: str = "planned"
    events: list[dict] = field(default_factory=list)


class LeadAgent:
    """The only agent the operator needs to address directly."""

    def __init__(
        self,
        *,
        team_builder=None,
        context_policy=None,
        lifecycle=None,
        optimizer=None,
        control_tower=None,
    ):
        self.team_builder = team_builder or DynamicTeamBuilder()
        self.context_policy = context_policy or ContextPolicy()
        self.lifecycle = lifecycle or OrchestratedAgentLifecycle()
        self.optimizer = optimizer or QualityCostOptimizer()
        self.control_tower = control_tower or ControlTower()
        self.missions: dict[str, LeadMission] = {}
        self.work_orders = None

    def plan(
        self,
        mission_id,
        project_id,
        objective,
        *,
        risk="low",
        required_quality=0.8,
    ):
        if not mission_id.strip() or not project_id.strip() or not objective.strip():
            raise ValueError("mission_id, project_id and objective are required")
        plan = self.team_builder.build(mission_id, objective, risk=risk)
        self.missions[mission_id] = LeadMission(
            mission_id,
            project_id,
            objective,
            risk,
            required_quality,
            tuple(role.role for role in plan.requirements),
        )
        return plan

    def activate_role(self, mission_id, role, agent_id):
        mission = self.missions[mission_id]
        if role not in mission.active_roles:
            raise ValueError("role is not required by this mission")
        self.lifecycle.activate(agent_id, "Lead activated role " + role)
        self.missions[mission_id] = LeadMission(
            mission.mission_id,
            mission.project_id,
            mission.objective,
            mission.risk,
            mission.required_quality,
            mission.active_roles,
            "running",
            mission.events,
        )

    def attach_work_order_engine(self, engine):
        """Use the canonical work-order engine; no second task queue."""
        if engine is None or not callable(getattr(engine, "create", None)):
            raise ValueError("work-order engine with create() is required")
        self.work_orders = engine

    def dispatch(
        self,
        mission_id,
        agent_id,
        title,
        objective,
        *,
        acceptance_criteria=(),
        max_context_tokens=0,
        budget_usd=0.0,
        dependencies=(),
        priority="normal",
    ):
        """Dispatch only to an active agent and only via the attached engine."""
        try:
            mission = self.missions[mission_id]
        except KeyError as error:
            raise ValueError("unknown mission: " + str(mission_id)) from error
        if self.work_orders is None:
            raise RuntimeError("work-order engine is not attached")
        if self.lifecycle.orchestration_state(agent_id) is not OrchestrationState.ACTIVE:
            raise PermissionError("agent is not active")
        if mission.state != "running":
            raise RuntimeError("mission is not running")
        if not title.strip() or not objective.strip():
            raise ValueError("title and objective are required")
        if max_context_tokens < 0 or budget_usd < 0:
            raise ValueError("budgets cannot be negative")
        return self.work_orders.create(
            project_id=mission.project_id,
            title=title,
            objective=objective,
            assigned_agent=agent_id,
            acceptance_criteria=tuple(acceptance_criteria),
            max_context_tokens=max_context_tokens,
            budget_usd=budget_usd,
            dependencies=tuple(dependencies),
            priority=priority,
        )

    def context_for(
        self,
        mission_id,
        agent_id,
        task_id,
        *,
        context_refs=(),
        artifact_refs=(),
        max_tokens=None,
    ):
        mission = self.missions[mission_id]
        return self.context_policy.grant(
            agent_id=agent_id,
            project_id=mission.project_id,
            task_id=task_id,
            context_refs=context_refs,
            artifact_refs=artifact_refs,
            max_tokens=max_tokens,
        )

    def pause_agent(self, agent_id, reason):
        return self.lifecycle.pause(agent_id, reason)

    def disable_agent(self, agent_id, reason):
        return self.lifecycle.disable(agent_id, reason)

    def tower(self, mission_id):
        mission = self.missions[mission_id]
        agents = [
            AgentView(agent_id, "", "active")
            for agent_id, state in self.lifecycle._orchestration_states.items()
            if state is OrchestrationState.ACTIVE
        ]
        return self.control_tower.snapshot(
            mission.mission_id,
            mission.project_id,
            mission.objective,
            mission.state,
            agents,
            events=len(mission.events),
        )
