"""The single Lead Agent: mission planning plus the work-order delegation layer.

It composes the existing Mission, WorkOrder, AgentMessageBus, ContextBroker and
Model Router rather than creating a second chat or protocol. Before S14a two
`LeadAgent` classes existed (here and in `agent_orchestrator`); this is now the
only one and `agent_orchestrator.LeadAgent` points here.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, replace
from typing import Iterable

from .agent_lifecycle import OrchestratedAgentLifecycle, OrchestrationState
from .agent_message_bus import AgentMessage, AgentMessageBus
from .agent_orchestrator import (
    AgentLifecycleManager,
    AgentSpec,
    CommunicationPacket,
    ContextBudgetPolicy,
    HandoffSubmissionConflict,
    PromptArchitect,
    PromptPackage,
    TeamBuilder,
    TeamPlan,
)
from .context_broker import ContextBroker, ContextRequest
from .context_policy import ContextPolicy
from .control_tower import AgentView, ControlTower
from .quality_cost_optimizer import QualityCostOptimizer
from .reusable_result import ResultDisposition, ReusableResult, assess_reuse
from .skill_catalog import resolve_skill_ids
from .team_builder import DynamicTeamBuilder
from .work_orders import WorkOrder, WorkOrderEngine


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
    """The only agent the operator needs to address directly.

    It delegates and never becomes a hidden shared chat. Every collaborator is
    optional so the planning part works alone; the delegation methods say clearly
    when the work-order engine, bus or context broker are missing.
    """

    def __init__(
        self,
        *,
        work_orders: WorkOrderEngine | None = None,
        bus: AgentMessageBus | None = None,
        context: ContextBroker | None = None,
        agents: Iterable[AgentSpec] = (),
        prompt_architect: PromptArchitect | None = None,
        dynamic_team=None,
        context_policy=None,
        lifecycle=None,
        optimizer=None,
        control_tower=None,
    ):
        self.work_orders = work_orders
        self.bus = bus
        self.context = context
        self.agents = {agent.agent_id: agent for agent in agents}
        self.prompts = prompt_architect or PromptArchitect()
        self.budgets = ContextBudgetPolicy()
        self.team_builder = TeamBuilder(self.agents.values())
        # Concurrency per assigned order (who is working on what).
        self.concurrency = AgentLifecycleManager(self.agents.values())
        # Orchestration state per agent (active, paused, disabled).
        self.lifecycle = lifecycle or OrchestratedAgentLifecycle()
        self.dynamic_team = dynamic_team or DynamicTeamBuilder()
        self.context_policy = context_policy or ContextPolicy()
        self.optimizer = optimizer or QualityCostOptimizer()
        self.control_tower = control_tower or ControlTower()
        self.missions: dict[str, LeadMission] = {}

    # -- Collaborators -----------------------------------------------------------

    def _engine(self) -> WorkOrderEngine:
        if self.work_orders is None:
            raise RuntimeError("work-order engine is not attached")
        return self.work_orders

    def _message_bus(self) -> AgentMessageBus:
        if self.bus is None:
            raise RuntimeError("agent message bus is not attached")
        return self.bus

    def attach_work_order_engine(self, engine):
        """Use the canonical work-order engine; no second task queue."""
        if engine is None or not callable(getattr(engine, "create", None)):
            raise ValueError("work-order engine with create() is required")
        self.work_orders = engine

    # -- Missions ----------------------------------------------------------------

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
        plan = self.dynamic_team.build(mission_id, objective, risk=risk)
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
        engine = self._engine()
        if self.lifecycle.orchestration_state(agent_id) is not OrchestrationState.ACTIVE:
            raise PermissionError("agent is not active")
        if mission.state != "running":
            raise RuntimeError("mission is not running")
        if not title.strip() or not objective.strip():
            raise ValueError("title and objective are required")
        if max_context_tokens < 0 or budget_usd < 0:
            raise ValueError("budgets cannot be negative")
        return engine.create(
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

    def agent_paused(self, agent_id) -> bool:
        return self.lifecycle.orchestration_state(agent_id) is OrchestrationState.PAUSED

    def resume_agent(self, agent_id, reason):
        """Riporta l'agente allo stato che aveva prima della pausa (S14b).

        Fuori pausa non cambia nulla; un agente disattivato resta disattivato."""
        if not self.agent_paused(agent_id):
            return None
        before = OrchestrationState.ACTIVE
        for event in reversed(self.lifecycle.orchestration_history()):
            if event.agent_id == agent_id and event.new_state is OrchestrationState.PAUSED:
                if event.old_state is not OrchestrationState.PAUSED:
                    before = event.old_state
                    break
        return self.lifecycle.transition_orchestration(agent_id, before, reason)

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

    # -- Work orders and handoffs ------------------------------------------------

    def create_team(
        self,
        *,
        project_id: str,
        mission_id: str,
        objective: str,
        required_capabilities: tuple[str, ...],
        acceptance_criteria: tuple[str, ...],
        max_agents: int = 6,
    ) -> TeamPlan:
        engine = self._engine()
        selected = self.team_builder.select(required_capabilities, max_agents=max_agents)
        orders: list[WorkOrder] = []
        for spec in selected:
            order = engine.create(
                project_id=project_id,
                title=f"{spec.role}: {objective[:80]}",
                objective=objective,
                acceptance_criteria=acceptance_criteria,
                priority="normal",
                max_context_tokens=self.budgets.allocate(
                    agent=spec,
                    order=WorkOrder(
                        id="planning",
                        title="planning",
                        objective=objective,
                        project_id=project_id,
                        max_context_tokens=spec.max_context_tokens,
                    ),
                ),
            )
            orders.append(order)
        groups = self._parallel_groups(orders)
        return TeamPlan(
            mission_id=mission_id,
            project_id=project_id,
            lead_agent="lead",
            specialists=tuple(spec.agent_id for spec in selected),
            work_order_ids=tuple(order.id for order in orders),
            parallel_groups=groups,
        )

    def assign(self, order_id: str, agent_id: str) -> WorkOrder:
        if agent_id not in self.agents:
            raise ValueError("unknown agent: " + agent_id)
        order = self._engine().assign(order_id, agent_id)
        self.concurrency.activate(agent_id, order_id)
        return order

    def prepare_prompt(
        self,
        order_id: str,
        agent_id: str,
        *,
        need: str = "",
        extra_constraints: tuple[str, ...] = (),
    ) -> PromptPackage:
        order = self._engine().get(order_id)
        agent = self.agents[agent_id]
        budget = self.budgets.allocate(agent=agent, order=order)
        context = ""
        refs: tuple[str, ...] = ()
        if need:
            if self.context is None:
                raise RuntimeError("context broker is not attached")
            answer = self.context.request(
                ContextRequest(
                    requester=agent_id,
                    need=need,
                    project_id=order.project_id,
                    task_id=order.id,
                    max_answer_tokens=budget,
                    context_refs=order.artifact_refs,
                    detail_level="focused",
                )
            )
            context, refs = answer.answer, answer.refs
        active_skills = resolve_skill_ids(
            agent_skills=agent.skills,
            work_order_text=f"{order.title} {order.objective} {need}",
        )
        # Import locally to keep the policy's AgentSpec dependency acyclic.
        from .skill_tool_policy import SkillToolPolicy

        runtime = SkillToolPolicy().resolve(agent=agent, order=order, need=need)
        package = self.prompts.build(
            agent=agent,
            order=order,
            context=context,
            context_refs=refs,
            extra_constraints=extra_constraints,
            token_budget=budget,
            active_skills=active_skills,
            authorized_tools=runtime.authorized_tools,
            model_alias=runtime.model_alias,
        )
        quality = self.prompts.critique(package)
        if quality.missing:
            raise ValueError("prompt contract incomplete: " + ", ".join(quality.missing))
        return package

    def _handoff_message(self, packet: CommunicationPacket, order: WorkOrder) -> AgentMessage:
        if packet.recipient not in self.agents or packet.recipient == packet.sender:
            raise ValueError("handoff requires a different, registered recipient")
        if packet.sender not in {"lead", order.assigned_agent} or not packet.sender.strip():
            raise ValueError("handoff sender must be the lead or assigned agent")
        if not packet.requested_action.strip():
            raise ValueError("handoff requires a next action")
        evidence = tuple(dict.fromkeys(ref.strip() for ref in packet.artifact_refs if ref.strip()))
        if not evidence:
            raise ValueError("handoff requires an evidence reference")
        return AgentMessage(
            type="handoff",
            sender=packet.sender,
            recipient=packet.recipient,
            summary=packet.summary[:240],
            project_id=order.project_id,
            task_id=order.id,
            artifact_refs=evidence,
            objective=order.objective,
            work_order_revision=order.revision,
            open_questions=tuple(q.strip() for q in packet.open_questions if q.strip()),
            context_refs=packet.context_refs,
            requested_action=packet.requested_action,
            max_context_tokens=packet.max_context_tokens,
            priority=packet.priority,
            correlation_id=packet.work_order_id,
        )

    def send(self, packet: CommunicationPacket, *, operator_id: str = "") -> str:
        """Propose a documented handoff without changing assignment or permissions."""
        order = self._engine().get(packet.work_order_id)
        return self._message_bus().publish(
            self._handoff_message(packet, order), operator_id=operator_id
        )

    def send_from_panel(
        self,
        packet: CommunicationPacket,
        *,
        operator_id: str,
        expected_revision: int,
        submission_id: str = "",
        require_original_revision: bool = False,
    ) -> str:
        """Record one proposal for the same browser request and order."""
        engine, bus = self._engine(), self._message_bus()
        repository = engine.repository
        if not operator_id or bus.repository is not repository:
            raise ValueError("Manca l’identità dell’operatore o l’archivio condiviso.")
        if submission_id and not re.fullmatch(r"[a-f0-9]{32}", submission_id):
            raise ValueError("Identificatore dell’invio non valido.")
        with repository.transaction():
            order = engine.get(packet.work_order_id)
            message = self._handoff_message(packet, order)
            if submission_id:
                digest = hashlib.sha256(
                    f"handoff:{operator_id}:{order.id}:{submission_id}".encode()
                ).hexdigest()
                message = replace(message, message_id="msg_" + digest[:32])
                previous = next(
                    (m for m in bus.handoffs_for(order.id) if m.message_id == message.message_id),
                    None,
                )
                if previous is not None:
                    # A receipt is not a new handoff and never updates its revision.
                    if (
                        require_original_revision
                        and previous.work_order_revision != expected_revision
                    ) or previous != replace(
                        message,
                        objective=previous.objective,
                        work_order_revision=previous.work_order_revision,
                    ):
                        raise HandoffSubmissionConflict("L’invio è già legato a un’altra consegna.")
                    return previous.message_id
            if order.revision != expected_revision or order.state != "assigned":
                raise HandoffSubmissionConflict(
                    "L’incarico è cambiato o è già stato avviato. Riapri il pannello e verifica lo stato."
                )
            if packet.recipient == order.assigned_agent:
                raise ValueError("Scegli un agente diverso da quello già assegnato.")
            repository.append_event(bus.message_event(message, operator_id=operator_id))
        bus.notify(message)
        return message.message_id

    def accept_handoff(self, message_id: str, recipient: str) -> WorkOrder:
        if recipient not in self.agents:
            raise ValueError("unknown agent: " + recipient)
        return self._engine().accept_handoff(message_id, recipient)

    def reuse_or_regenerate(
        self,
        result: ReusableResult | None,
        *,
        required_parts: tuple[str, ...] = (),
        quality_threshold: float = 0.8,
    ) -> ResultDisposition:
        return assess_reuse(
            result,
            required_parts=required_parts,
            quality_threshold=quality_threshold,
        ).disposition

    @staticmethod
    def _parallel_groups(orders: list[WorkOrder]) -> tuple[tuple[str, ...], ...]:
        # Orders generated by this planner are independent by default.  Dependency
        # edges can be added later; the groups are intentionally explicit.
        return (tuple(order.id for order in orders),)
