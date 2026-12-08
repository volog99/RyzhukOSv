from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol

from .local_simulation_runtime import (
    LocalSimulation,
    SimulationAgent,
    SimulationEvent,
    SimulationEventStore,
)
from .mirofish_native import SimulationDataset


@dataclass(frozen=True)
class SimulationAgentState:
    agent_id: str
    role: str
    traits: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SimulationWorld:
    world_id: str
    project_id: str
    graph_id: str
    state: Mapping[str, Any] = field(default_factory=dict)
    round_number: int = 0


@dataclass(frozen=True)
class SimulationObservation:
    agent_id: str
    round_number: int
    visible_state: Mapping[str, Any]


@dataclass(frozen=True)
class SimulationActionProposal:
    action_id: str
    agent_id: str
    action_type: str
    target: str | None = None
    parameters: Mapping[str, Any] = field(default_factory=dict)
    evidence_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class SimulationActionResult:
    action_id: str
    accepted: bool
    reason: str
    state_patch: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SimulationEvidence:
    simulation_id: str
    rounds_completed: int
    event_count: int
    accepted_actions: int
    rejected_actions: int
    confidence: float
    outcome: Mapping[str, Any]


class SimulationActionPolicy(Protocol):
    def propose(
        self,
        agent: SimulationAgentState,
        observation: SimulationObservation,
        allowed_actions: tuple[str, ...],
    ) -> tuple[SimulationActionProposal, ...]: ...


class DeterministicActionPolicy:
    def __init__(self, action_type: str = "observe") -> None:
        if not action_type or action_type.startswith("_"):
            raise ValueError("action_type must be explicit")
        self.action_type = action_type

    def propose(
        self,
        agent: SimulationAgentState,
        observation: SimulationObservation,
        allowed_actions: tuple[str, ...],
    ) -> tuple[SimulationActionProposal, ...]:
        if self.action_type not in allowed_actions:
            return ()
        return (
            SimulationActionProposal(
                action_id=f"{agent.agent_id}:{observation.round_number}:{self.action_type}",
                agent_id=agent.agent_id,
                action_type=self.action_type,
            ),
        )


class LocalAgentWorldSimulator:
    def __init__(
        self,
        events: SimulationEventStore | None = None,
        *,
        max_events_per_round: int = 100,
    ) -> None:
        if max_events_per_round < 1:
            raise ValueError("max_events_per_round must be positive")
        self.events = events or SimulationEventStore()
        self.max_events_per_round = max_events_per_round

    def create_world(
        self,
        dataset: SimulationDataset,
        *,
        initial_state: Mapping[str, Any] | None = None,
    ) -> SimulationWorld:
        state = dict(initial_state or {})
        state["entity_count"] = len(dataset.payload.get("entities", ()))
        state["relation_count"] = len(dataset.payload.get("relations", ()))
        return SimulationWorld(
            world_id=f"{dataset.project_id}:{dataset.graph_id}:world",
            project_id=dataset.project_id,
            graph_id=dataset.graph_id,
            state=state,
        )

    def run(
        self,
        simulation: LocalSimulation,
        world: SimulationWorld,
        *,
        agents: tuple[SimulationAgent, ...],
        allowed_actions: tuple[str, ...],
        policy: SimulationActionPolicy,
    ) -> tuple[SimulationWorld, SimulationEvidence]:
        if not agents:
            raise ValueError("at least one simulation agent is required")
        if not allowed_actions:
            raise ValueError("at least one allowed action is required")
        if len(set(allowed_actions)) != len(allowed_actions):
            raise ValueError("allowed actions must be unique")

        states = tuple(SimulationAgentState(a.agent_id, a.role, dict(a.traits)) for a in agents)
        current = world
        accepted = rejected = event_count = 0

        for round_number in range(1, simulation.max_rounds + 1):
            visible = dict(current.state)
            round_events = 0
            for agent in states:
                observation = SimulationObservation(agent.agent_id, round_number, visible)
                proposals = policy.propose(agent, observation, allowed_actions)
                capacity = self.max_events_per_round - round_events
                for proposal in proposals[:capacity]:
                    result = self._apply(proposal, allowed_actions)
                    self.events.append(
                        SimulationEvent(
                            event_id=f"{simulation.simulation_id}:{round_number}:{proposal.action_id}",
                            simulation_id=simulation.simulation_id,
                            agent_id=proposal.agent_id,
                            event_type="action_applied" if result.accepted else "action_rejected",
                            payload={
                                "round": round_number,
                                "action_type": proposal.action_type,
                                "target": proposal.target,
                                "reason": result.reason,
                                "state_patch": dict(result.state_patch),
                            },
                            created_at=f"{round_number:08d}:{round_events:08d}",
                        )
                    )
                    event_count += 1
                    round_events += 1
                    if result.accepted:
                        accepted += 1
                        patched = dict(current.state)
                        patched.update(result.state_patch)
                        current = SimulationWorld(
                            current.world_id,
                            current.project_id,
                            current.graph_id,
                            patched,
                            round_number,
                        )
                    else:
                        rejected += 1
                if round_events >= self.max_events_per_round:
                    break
            current = SimulationWorld(
                current.world_id,
                current.project_id,
                current.graph_id,
                dict(current.state),
                round_number,
            )

        confidence = 0.0 if event_count == 0 else min(1.0, accepted / event_count)
        return current, SimulationEvidence(
            simulation_id=simulation.simulation_id,
            rounds_completed=simulation.max_rounds,
            event_count=event_count,
            accepted_actions=accepted,
            rejected_actions=rejected,
            confidence=confidence,
            outcome={"world_state": dict(current.state)},
        )

    @staticmethod
    def _apply(
        proposal: SimulationActionProposal,
        allowed_actions: tuple[str, ...],
    ) -> SimulationActionResult:
        if proposal.action_type not in allowed_actions:
            return SimulationActionResult(proposal.action_id, False, "action_not_allowed")
        if not proposal.agent_id:
            return SimulationActionResult(proposal.action_id, False, "agent_id_required")
        return SimulationActionResult(
            proposal.action_id,
            True,
            "explicit_action_accepted",
            {"last_action": proposal.action_id},
        )


__all__ = [
    "DeterministicActionPolicy",
    "LocalAgentWorldSimulator",
    "SimulationActionPolicy",
    "SimulationActionProposal",
    "SimulationActionResult",
    "SimulationAgentState",
    "SimulationEvidence",
    "SimulationObservation",
    "SimulationWorld",
]
