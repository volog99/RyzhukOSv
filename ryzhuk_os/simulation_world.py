"""Bounded local agent/world simulation contracts.

The simulation layer consumes only a derived SimulationDataset. Agents observe a
bounded world snapshot and choose from explicit action proposals. No tools,
repository access, secrets, or source documents are available here.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Mapping, Protocol

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .local_simulation_runtime import LocalSimulation, SimulationAgent, SimulationEventStore
    from .mirofish_native import SimulationDataset


@dataclass(frozen=True)
class SimulationAgentState:
    agent_id: str
    role: str
    traits: Mapping[str, Any] = field(default_factory=dict)
    beliefs: Mapping[str, Any] = field(default_factory=dict)
    resources: Mapping[str, float] = field(default_factory=dict)
    last_observation: tuple[str, ...] = ()


@dataclass(frozen=True)
class SimulationWorld:
    world_id: str
    project_id: str
    graph_id: str
    round_number: int
    state: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SimulationObservation:
    agent_id: str
    round_number: int
    visible_state: Mapping[str, Any]
    evidence_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class SimulationActionProposal:
    action_id: str
    agent_id: str
    action_type: str
    target: str = ""
    parameters: Mapping[str, Any] = field(default_factory=dict)
    evidence_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class SimulationActionResult:
    action_id: str
    accepted: bool
    reason: str


@dataclass(frozen=True)
class SimulationEvidence:
    simulation_id: str
    rounds: int
    event_count: int
    key_events: tuple[str, ...]
    confidence: float
    outcome: Mapping[str, Any]


@dataclass(frozen=True)
class SimulationPolicy:
    allowed_actions: tuple[str, ...] = ("observe", "set_state")
    max_events_per_round: int = 100
    max_agents: int = 100
    min_confidence: float = 0.65

    def __post_init__(self) -> None:
        if not self.allowed_actions:
            raise ValueError("at least one action type is required")
        if self.max_events_per_round < 1 or self.max_agents < 1:
            raise ValueError("simulation bounds must be positive")
        if not 0.0 <= self.min_confidence <= 1.0:
            raise ValueError("min_confidence must be between 0 and 1")


class SimulationActionSelector(Protocol):
    def propose(
        self,
        agent: SimulationAgentState,
        observation: SimulationObservation,
        *,
        round_number: int,
    ) -> tuple[SimulationActionProposal, ...]: ...


class DeterministicActionSelector:
    """Selects explicit actions from agent traits; never invents tool calls."""

    def propose(
        self,
        agent: SimulationAgentState,
        observation: SimulationObservation,
        *,
        round_number: int,
    ) -> tuple[SimulationActionProposal, ...]:
        action_type = str(agent.traits.get("action_type", "observe"))
        if action_type not in {"observe", "set_state"}:
            action_type = "observe"
        parameters: dict[str, Any] = {}
        if action_type == "set_state":
            key = str(agent.traits.get("state_key", "last_actor"))
            value = str(agent.traits.get("state_value", agent.agent_id))
            parameters = {"key": key, "value": value}
        return (
            SimulationActionProposal(
                action_id=f"{agent.agent_id}:{round_number}:0",
                agent_id=agent.agent_id,
                action_type=action_type,
                parameters=parameters,
                evidence_refs=observation.evidence_refs,
            ),
        )


class SimulationWorldEngine:
    """Executes bounded, deterministic action proposals against a local world."""

    def __init__(
        self,
        *,
        events: "SimulationEventStore | None" = None,
        policy: SimulationPolicy | None = None,
        selector: SimulationActionSelector | None = None,
    ) -> None:
        self.events = events or SimulationEventStore()
        self.policy = policy or SimulationPolicy()
        self.selector = selector or DeterministicActionSelector()

    def create_world(
        self, dataset: "SimulationDataset", *, initial_state: Mapping[str, Any] | None = None
    ) -> SimulationWorld:
        return SimulationWorld(
            world_id=f"{dataset.project_id}:{dataset.graph_id}:world",
            project_id=dataset.project_id,
            graph_id=dataset.graph_id,
            round_number=0,
            state=dict(initial_state or {}),
        )

    def run(
        self,
        simulation: "LocalSimulation",
        world: SimulationWorld,
        *,
        agents: tuple["SimulationAgent", ...],
    ) -> tuple["LocalSimulation", SimulationWorld, SimulationEvidence]:
        from .local_simulation_runtime import SimulationEvent, _now

        if len(agents) > self.policy.max_agents:
            raise ValueError("agent count exceeds simulation policy")
        if not agents:
            raise ValueError("at least one simulation agent is required")
        ordered = tuple(sorted(agents, key=lambda a: a.agent_id))
        states = {
            a.agent_id: SimulationAgentState(a.agent_id, a.role, dict(a.traits)) for a in ordered
        }
        if simulation.project_id != world.project_id or simulation.graph_id != world.graph_id:
            raise ValueError("simulation and world identifiers do not match")

        current = world
        total_events = 0
        key_events: list[str] = []
        for round_number in range(1, simulation.max_rounds + 1):
            current = replace(current, round_number=round_number)
            round_events = 0
            for agent in ordered:
                state = states[agent.agent_id]
                visible = dict(current.state)
                observation = SimulationObservation(
                    agent_id=agent.agent_id,
                    round_number=round_number,
                    visible_state=visible,
                )
                states[agent.agent_id] = replace(
                    state,
                    last_observation=tuple(sorted(str(k) for k in visible)),
                )
                proposals = self.selector.propose(
                    states[agent.agent_id], observation, round_number=round_number
                )
                for proposal in proposals:
                    if round_events >= self.policy.max_events_per_round:
                        raise ValueError("round event budget exceeded")
                    result, current = self._apply(current, proposal)
                    event_type = "action_applied" if result.accepted else "action_rejected"
                    event_id = f"{simulation.simulation_id}:{round_number}:{proposal.action_id}:{event_type}"
                    self.events.append(
                        SimulationEvent(
                            event_id=event_id,
                            simulation_id=simulation.simulation_id,
                            agent_id=proposal.agent_id,
                            event_type=event_type,
                            payload={
                                "round": round_number,
                                "action_type": proposal.action_type,
                                "target": proposal.target,
                                "accepted": result.accepted,
                                "reason": result.reason,
                                "parameters": dict(proposal.parameters),
                            },
                            created_at=_now(),
                        )
                    )
                    round_events += 1
                    total_events += 1
                    if result.accepted and proposal.action_type != "observe":
                        current = replace(current, state=dict(current.state))
                        if proposal.action_type == "set_state":
                            key_events.append(
                                f"{proposal.agent_id}:{proposal.parameters.get('key')}"
                            )
            if round_events == 0:
                raise ValueError("simulation round produced no events")

        evidence = self.build_evidence(simulation, total_events, tuple(key_events))
        completed = replace(simulation, status="completed", round_number=simulation.max_rounds)
        return completed, current, evidence

    def _apply(
        self, world: SimulationWorld, proposal: SimulationActionProposal
    ) -> tuple[SimulationActionResult, SimulationWorld]:
        if proposal.action_type not in self.policy.allowed_actions:
            return SimulationActionResult(
                proposal.action_id, False, "action type not allowed"
            ), world
        if proposal.action_type == "observe":
            return SimulationActionResult(proposal.action_id, True, "observation recorded"), world
        if proposal.action_type == "set_state":
            key = proposal.parameters.get("key")
            if not isinstance(key, str) or not key.strip():
                return SimulationActionResult(
                    proposal.action_id, False, "state key is required"
                ), world
            if len(key) > 128:
                return SimulationActionResult(
                    proposal.action_id, False, "state key exceeds bound"
                ), world
            updated = dict(world.state)
            updated[key] = proposal.parameters.get("value")
            return SimulationActionResult(proposal.action_id, True, "state updated"), replace(
                world, state=updated
            )
        return SimulationActionResult(proposal.action_id, False, "unsupported action"), world

    @staticmethod
    def build_evidence(
        simulation: LocalSimulation, event_count: int, key_events: tuple[str, ...]
    ) -> SimulationEvidence:
        confidence = 1.0 if event_count > 0 and simulation.max_rounds > 0 else 0.0
        return SimulationEvidence(
            simulation_id=simulation.simulation_id,
            rounds=simulation.max_rounds,
            event_count=event_count,
            key_events=key_events,
            confidence=confidence,
            outcome={"status": "completed", "event_count": event_count},
        )


__all__ = [
    "DeterministicActionSelector",
    "SimulationActionProposal",
    "SimulationActionResult",
    "SimulationActionSelector",
    "SimulationAgentState",
    "SimulationEvidence",
    "SimulationObservation",
    "SimulationPolicy",
    "SimulationWorld",
    "SimulationWorldEngine",
]
