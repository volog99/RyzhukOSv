"""Core orchestration primitives for the Ryzhuk OS agent organization.

The module is deliberately provider/model agnostic.  It coordinates specialist
agents through small structured packets instead of shared conversations.

Design goals:
- one Lead/Supervisor owns the mission state;
- a Prompt Architect prepares role-specific prompts from the work order;
- context is requested by reference and capped before model execution;
- messages carry summaries, references and explicit token budgets;
- agents remain dormant until assigned work;
- parallel work is allowed only for independent tasks;
- reviewers can require independent-provider routing;
- partial results are reused before regeneration;
- every decision has a deterministic reason suitable for the ledger/UI.

This is an orchestration policy layer.  It does not call a provider itself.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass, replace
from enum import Enum
from typing import Iterable

from .agent_message_bus import AgentMessage, AgentMessageBus
from .context_broker import ContextBroker, ContextRequest
from .reusable_result import ResultDisposition, ReusableResult, assess_reuse
from .skill_catalog import resolve_skill_ids
from .work_orders import WorkOrder, WorkOrderEngine


class AgentState(str, Enum):
    DORMANT = "dormant"
    READY = "ready"
    WORKING = "working"
    BLOCKED = "blocked"
    REVIEW = "review"
    COMPLETED = "completed"
    FAILED = "failed"


class WorkKind(str, Enum):
    ANALYZE = "analyze"
    DESIGN = "design"
    IMPLEMENT = "implement"
    TEST = "test"
    REVIEW = "review"
    SECURITY = "security"
    RESEARCH = "research"


@dataclass(frozen=True)
class AgentSpec:
    agent_id: str
    role: str
    capabilities: tuple[str, ...]
    skills: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    system_rules: tuple[str, ...] = ()
    preferred_context_tokens: int = 4000
    max_context_tokens: int = 12000
    max_parallel_tasks: int = 1
    can_write: bool = False
    can_review: bool = False
    can_spawn: bool = False

    def __post_init__(self) -> None:
        if not self.agent_id.strip() or not self.role.strip():
            raise ValueError("agent_id and role are required")
        if any(not skill.strip() for skill in self.skills):
            raise ValueError("skills must contain non-empty identifiers")
        if any(not tool.strip() for tool in self.tools):
            raise ValueError("tools must contain non-empty identifiers")
        if self.preferred_context_tokens < 1:
            raise ValueError("preferred_context_tokens must be positive")
        if self.max_context_tokens < self.preferred_context_tokens:
            raise ValueError("max_context_tokens must cover preferred context")
        if self.max_parallel_tasks < 1:
            raise ValueError("max_parallel_tasks must be positive")


@dataclass(frozen=True)
class PromptPackage:
    prompt_id: str
    agent_id: str
    work_order_id: str
    system_prompt: str
    task_prompt: str
    context_refs: tuple[str, ...]
    constraints: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    token_budget: int
    estimated_input_tokens: int
    cache_key: str
    authorized_tools: tuple[str, ...] = ()
    model_alias: str = ""

    @property
    def text(self) -> str:
        return self.system_prompt + "\n\n" + self.task_prompt


@dataclass(frozen=True)
class CommunicationPacket:
    sender: str
    recipient: str
    work_order_id: str
    summary: str
    requested_action: str = ""
    artifact_refs: tuple[str, ...] = ()
    context_refs: tuple[str, ...] = ()
    max_context_tokens: int = 0
    priority: str = "normal"
    open_questions: tuple[str, ...] = ()


@dataclass(frozen=True)
class TeamPlan:
    mission_id: str
    project_id: str
    lead_agent: str
    specialists: tuple[str, ...]
    work_order_ids: tuple[str, ...]
    parallel_groups: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class PromptQuality:
    score: float
    missing: tuple[str, ...]
    warnings: tuple[str, ...]


class PromptArchitect:
    """Specialist that converts a work order into a compact execution prompt.

    It is intentionally deterministic.  A model can later be used to improve
    the wording, but the safety/acceptance contract is generated locally first.
    """

    _FILLER = re.compile(r"\b(please|kindly|just|basically|really|very)\b", re.I)

    def build(
        self,
        *,
        agent: AgentSpec,
        order: WorkOrder,
        context: str = "",
        context_refs: tuple[str, ...] = (),
        extra_constraints: tuple[str, ...] = (),
        token_budget: int | None = None,
        active_skills: tuple[str, ...] = (),
        authorized_tools: tuple[str, ...] = (),
        model_alias: str = "",
    ) -> PromptPackage:
        criteria = tuple(order.acceptance_criteria)
        constraints = tuple(
            dict.fromkeys(
                (
                    "Work only within the assigned objective.",
                    "Do not invent missing repository facts; request targeted context.",
                    "Return a concise result with evidence and artifact references.",
                    *agent.system_rules,
                    *extra_constraints,
                )
            )
        )
        context_block = context.strip()
        if context_block:
            context_block = "\nTARGETED CONTEXT (use only what is relevant):\n" + context_block
        task = (
            f"WORK ORDER: {order.id}\n"
            f"ROLE: {agent.role}\n"
            f"OBJECTIVE: {order.objective}\n"
            f"WORK KIND: {self._infer_kind(order)}\n"
            f"ACTIVE SKILLS: {self._bullets(active_skills)}\n"
            f"AUTHORIZED TOOLS: {self._bullets(authorized_tools)}\n"
            f"ACCEPTANCE: {self._bullets(criteria)}\n"
            f"CONSTRAINTS: {self._bullets(constraints)}"
            f"{context_block}\n"
            "OUTPUT CONTRACT:\n"
            "1. Result summary (short).\n"
            "2. Evidence/references.\n"
            "3. Artifacts changed or created.\n"
            "4. Remaining risks/blockers.\n"
            "5. Next action, only if needed."
        )
        system = (
            "You are a specialist agent inside Ryzhuk OS. "
            "The Lead Agent owns the mission. Do not broaden scope, duplicate "
            "another agent's work, or make unapproved product decisions. "
            "Use only the tools listed in AUTHORIZED TOOLS; never invent permissions."
        )
        budget = token_budget or order.max_context_tokens or agent.preferred_context_tokens
        estimated = self.estimate_tokens(system + task)
        return PromptPackage(
            prompt_id="prm_" + uuid.uuid4().hex,
            agent_id=agent.agent_id,
            work_order_id=order.id,
            system_prompt=system,
            task_prompt=task,
            context_refs=tuple(dict.fromkeys(context_refs)),
            constraints=constraints,
            acceptance_criteria=criteria,
            token_budget=min(max(estimated, 1), max(budget, 1)),
            estimated_input_tokens=estimated,
            cache_key=self.cache_key(agent, order, context_refs, extra_constraints),
            authorized_tools=tuple(authorized_tools),
            model_alias=model_alias,
        )

    def critique(self, package: PromptPackage) -> PromptQuality:
        missing: list[str] = []
        warnings: list[str] = []
        text = package.text
        if "OBJECTIVE:" not in text:
            missing.append("objective")
        if "ACCEPTANCE:" not in text:
            missing.append("acceptance criteria")
        if "OUTPUT CONTRACT:" not in text:
            missing.append("output contract")
        if not package.context_refs and "TARGETED CONTEXT" in text:
            warnings.append("context text supplied without references")
        if self._FILLER.search(text):
            warnings.append("remove filler language")
        score = max(0.0, min(1.0, 1.0 - 0.2 * len(missing) - 0.05 * len(warnings)))
        return PromptQuality(score, tuple(missing), tuple(warnings))

    @staticmethod
    def cache_key(
        agent: AgentSpec,
        order: WorkOrder,
        context_refs: Iterable[str],
        constraints: Iterable[str],
    ) -> str:
        raw = "|".join(
            (
                agent.agent_id,
                order.id,
                order.objective,
                *sorted(context_refs),
                *sorted(constraints),
            )
        )
        return hashlib.sha256(raw.encode()).hexdigest()

    @staticmethod
    def estimate_tokens(text: str) -> int:
        return max(1, (len(text) + 3) // 4)

    @staticmethod
    def _bullets(values: Iterable[str]) -> str:
        items = [value.strip() for value in values if value.strip()]
        return "\n".join("- " + value for value in items) or "- none"

    @staticmethod
    def _infer_kind(order: WorkOrder) -> str:
        title = (order.title + " " + order.objective).lower()
        for kind in WorkKind:
            if kind.value in title:
                return kind.value
        return WorkKind.IMPLEMENT.value


class ContextBudgetPolicy:
    """Allocates the smallest useful context slice before escalating."""

    def allocate(
        self,
        *,
        agent: AgentSpec,
        order: WorkOrder,
        requested_tokens: int | None = None,
        urgency: str = "normal",
    ) -> int:
        requested = requested_tokens or agent.preferred_context_tokens
        cap = min(agent.max_context_tokens, order.max_context_tokens or agent.max_context_tokens)
        if urgency == "urgent":
            return min(cap, max(requested, agent.preferred_context_tokens))
        return min(cap, requested)

    def escalation(self, current: int, cap: int, *, confidence: float) -> int:
        if confidence >= 0.8 or current >= cap:
            return current
        return min(cap, max(current + 512, int(current * 1.5)))


class AgentLifecycleManager:
    """Keeps agents dormant until work exists and limits active concurrency."""

    def __init__(self, specs: Iterable[AgentSpec]):
        self.specs = {spec.agent_id: spec for spec in specs}
        self.states = {spec.agent_id: AgentState.DORMANT for spec in specs}
        self.active_tasks: dict[str, set[str]] = {spec.agent_id: set() for spec in specs}

    def activate(self, agent_id: str, work_order_id: str) -> None:
        spec = self.specs[agent_id]
        active = self.active_tasks[agent_id]
        if len(active) >= spec.max_parallel_tasks:
            raise RuntimeError(f"agent {agent_id} concurrency limit reached")
        active.add(work_order_id)
        self.states[agent_id] = AgentState.WORKING

    def deactivate(
        self, agent_id: str, work_order_id: str, state: AgentState = AgentState.READY
    ) -> None:
        self.active_tasks[agent_id].discard(work_order_id)
        self.states[agent_id] = state if self.active_tasks[agent_id] else AgentState.DORMANT

    def dormant(self) -> tuple[str, ...]:
        return tuple(
            agent_id for agent_id, state in self.states.items() if state is AgentState.DORMANT
        )


class TeamBuilder:
    """Selects the smallest specialist team covering the work-order capabilities."""

    def __init__(self, specs: Iterable[AgentSpec]):
        self.specs = tuple(specs)

    def select(
        self, required_capabilities: Iterable[str], *, max_agents: int = 6
    ) -> tuple[AgentSpec, ...]:
        required = set(required_capabilities)
        selected: list[AgentSpec] = []
        covered: set[str] = set()
        for spec in sorted(
            self.specs, key=lambda item: (-len(set(item.capabilities) & required), item.agent_id)
        ):
            gain = set(spec.capabilities) & required - covered
            if gain:
                selected.append(spec)
                covered.update(gain)
                if covered >= required or len(selected) >= max_agents:
                    break
        if required - covered:
            missing = ", ".join(sorted(required - covered))
            raise ValueError("no specialist coverage for: " + missing)
        return tuple(selected)


class HandoffSubmissionConflict(ValueError):
    """The proposal no longer matches the original request or order revision."""


class LeadAgent:
    """Mission coordinator; it delegates and never becomes a hidden shared chat."""

    def __init__(
        self,
        *,
        work_orders: WorkOrderEngine,
        bus: AgentMessageBus,
        context: ContextBroker,
        agents: Iterable[AgentSpec],
        prompt_architect: PromptArchitect | None = None,
    ):
        self.work_orders = work_orders
        self.bus = bus
        self.context = context
        self.agents = {agent.agent_id: agent for agent in agents}
        self.prompts = prompt_architect or PromptArchitect()
        self.budgets = ContextBudgetPolicy()
        self.team_builder = TeamBuilder(self.agents.values())
        self.lifecycle = AgentLifecycleManager(self.agents.values())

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
        selected = self.team_builder.select(required_capabilities, max_agents=max_agents)
        orders: list[WorkOrder] = []
        for spec in selected:
            order = self.work_orders.create(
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
        order = self.work_orders.assign(order_id, agent_id)
        self.lifecycle.activate(agent_id, order_id)
        return order

    def prepare_prompt(
        self,
        order_id: str,
        agent_id: str,
        *,
        need: str = "",
        extra_constraints: tuple[str, ...] = (),
    ) -> PromptPackage:
        order = self.work_orders.get(order_id)
        agent = self.agents[agent_id]
        budget = self.budgets.allocate(agent=agent, order=order)
        context = ""
        refs: tuple[str, ...] = ()
        if need:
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
        order = self.work_orders.get(packet.work_order_id)
        return self.bus.publish(self._handoff_message(packet, order), operator_id=operator_id)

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
        repository = self.work_orders.repository
        if not operator_id or self.bus.repository is not repository:
            raise ValueError("Manca l’identità dell’operatore o l’archivio condiviso.")
        if submission_id and not re.fullmatch(r"[a-f0-9]{32}", submission_id):
            raise ValueError("Identificatore dell’invio non valido.")
        with repository.transaction():
            order = self.work_orders.get(packet.work_order_id)
            message = self._handoff_message(packet, order)
            if submission_id:
                digest = hashlib.sha256(
                    f"handoff:{operator_id}:{order.id}:{submission_id}".encode()
                ).hexdigest()
                message = replace(message, message_id="msg_" + digest[:32])
                previous = next(
                    (
                        m
                        for m in self.bus.handoffs_for(order.id)
                        if m.message_id == message.message_id
                    ),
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
            repository.append_event(self.bus.message_event(message, operator_id=operator_id))
        self.bus.notify(message)
        return message.message_id

    def accept_handoff(self, message_id: str, recipient: str) -> WorkOrder:
        if recipient not in self.agents:
            raise ValueError("unknown agent: " + recipient)
        return self.work_orders.accept_handoff(message_id, recipient)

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


DEFAULT_AGENT_SPECS = (
    AgentSpec(
        "prompt-architect",
        "Prompt Architect",
        ("prompt-engineering", "context-optimization"),
        skills=("prompt-engineering", "context-engineering", "task-decomposition"),
        tools=("context-broker", "agent-message-bus"),
        system_rules=("Minimize instructions that do not affect acceptance.",),
        can_spawn=False,
    ),
    AgentSpec(
        "code-specialist",
        "Code Specialist",
        ("coding", "implementation", "testing"),
        skills=(
            "task-execution",
            "code-standards",
            "test-writing",
            "debugging",
            "git-workflow",
            "playwright-e2e",
        ),
        tools=("repository", "terminal", "test-runner", "playwright"),
        can_write=True,
    ),
    AgentSpec(
        "review-specialist",
        "Independent Reviewer",
        ("review", "quality", "security"),
        skills=(
            "code-review",
            "security-review",
            "quality-gates",
            "dependency-audit",
            "accessibility-review",
        ),
        tools=("repository", "static-analysis", "security-scanner"),
        can_review=True,
    ),
    AgentSpec(
        "research-specialist",
        "Research Specialist",
        ("research", "analysis"),
        skills=("deep-research", "repository-research", "source-validation", "mirofish-simulation"),
        tools=("web-search", "repository-search", "mirofish"),
    ),
    AgentSpec(
        "architecture-specialist",
        "Architecture Specialist",
        ("architecture", "design", "coding"),
        skills=("application-architecture", "api-design", "graph-engineering", "dynamic-workflow"),
        tools=("repository", "architecture-graph"),
    ),
)


__all__ = [
    "AgentLifecycleManager",
    "AgentSpec",
    "AgentState",
    "CommunicationPacket",
    "ContextBudgetPolicy",
    "DEFAULT_AGENT_SPECS",
    "LeadAgent",
    "PromptArchitect",
    "PromptPackage",
    "PromptQuality",
    "TeamBuilder",
    "TeamPlan",
    "WorkKind",
]
