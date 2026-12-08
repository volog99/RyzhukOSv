"""Local simulation runtime boundary."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Protocol

from .mirofish_native import SimulationDataset
from .simulation_world import (
    DeterministicActionSelector,
    SimulationActionProposal,
    SimulationAgentState,
    SimulationObservation,
    SimulationPolicy,
    SimulationWorld,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class SimulationAgent:
    agent_id: str
    role: str
    traits: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SimulationEvent:
    event_id: str
    simulation_id: str
    agent_id: str
    event_type: str
    payload: Mapping[str, Any]
    created_at: str


@dataclass(frozen=True)
class LocalSimulation:
    simulation_id: str
    project_id: str
    graph_id: str
    max_rounds: int
    status: str = "created"
    round_number: int = 0


class SimulationEventStore:
    """Durable local event store with deterministic sequence ordering."""

    def __init__(self, path: str = ":memory:") -> None:
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.execute("""CREATE TABLE IF NOT EXISTS simulation_events (
            event_id TEXT PRIMARY KEY, simulation_id TEXT NOT NULL,
            agent_id TEXT NOT NULL, event_type TEXT NOT NULL,
            payload_json TEXT NOT NULL, created_at TEXT NOT NULL,
            sequence INTEGER NOT NULL)""")
        self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_sim_events ON simulation_events(simulation_id, sequence)"
        )
        self._db.commit()

    def append(self, event: SimulationEvent) -> None:
        sequence = self._db.execute(
            "SELECT COALESCE(MAX(sequence), 0) + 1 FROM simulation_events WHERE simulation_id=?",
            (event.simulation_id,),
        ).fetchone()[0]
        self._db.execute(
            "INSERT OR REPLACE INTO simulation_events VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                event.event_id,
                event.simulation_id,
                event.agent_id,
                event.event_type,
                json.dumps(dict(event.payload), sort_keys=True),
                event.created_at,
                sequence,
            ),
        )
        self._db.commit()

    def list(self, simulation_id: str) -> tuple[SimulationEvent, ...]:
        rows = self._db.execute(
            "SELECT * FROM simulation_events WHERE simulation_id=? ORDER BY sequence",
            (simulation_id,),
        ).fetchall()
        return tuple(
            SimulationEvent(
                r["event_id"],
                r["simulation_id"],
                r["agent_id"],
                r["event_type"],
                json.loads(r["payload_json"]),
                r["created_at"],
            )
            for r in rows
        )

    def close(self) -> None:
        self._db.close()


class LocalSimulationEngine(Protocol):
    def create(self, dataset: SimulationDataset, *, max_rounds: int) -> LocalSimulation: ...
    def run(
        self, simulation: LocalSimulation, *, agents: tuple[SimulationAgent, ...]
    ) -> LocalSimulation: ...


class DeterministicSimulationEngine:
    """Bounded local engine using explicit proposals and action policy."""

    def __init__(
        self, events: SimulationEventStore | None = None, *, policy: SimulationPolicy | None = None
    ) -> None:
        self.events = events or SimulationEventStore()
        self.policy = policy or SimulationPolicy()
        self.selector = DeterministicActionSelector()

    def create(self, dataset: SimulationDataset, *, max_rounds: int) -> LocalSimulation:
        if max_rounds < 1 or max_rounds > 1000:
            raise ValueError("max_rounds must be between 1 and 1000")
        return LocalSimulation(
            f"{dataset.project_id}:{dataset.graph_id}",
            dataset.project_id,
            dataset.graph_id,
            max_rounds,
        )

    def run(
        self, simulation: LocalSimulation, *, agents: tuple[SimulationAgent, ...]
    ) -> LocalSimulation:
        if not agents:
            raise ValueError("at least one simulation agent is required")
        world = SimulationWorld(
            simulation.simulation_id, simulation.project_id, simulation.graph_id
        )
        states = {a.agent_id: SimulationAgentState(a.agent_id, a.role, a.traits) for a in agents}
        for round_number in range(1, simulation.max_rounds + 1):
            world = SimulationWorld(
                world.world_id, world.project_id, world.graph_id, dict(world.state), round_number
            )
            for agent in agents:
                state = states[agent.agent_id]
                observation = SimulationObservation(agent.agent_id, round_number, dict(world.state))
                states[agent.agent_id] = SimulationAgentState(
                    state.agent_id,
                    state.role,
                    state.traits,
                    state.beliefs,
                    state.resources,
                    observation.world_state,
                )
                self.events.append(
                    SimulationEvent(
                        f"{simulation.simulation_id}:{round_number}:{agent.agent_id}:observe",
                        simulation.simulation_id,
                        agent.agent_id,
                        "observation",
                        {"round": round_number, "world": observation.world_state},
                        _now(),
                    )
                )
                proposals = self._proposals(agent, observation)
                selected = self.selector.select(
                    proposals, allowed_actions=self.policy.allowed_actions
                )
                if selected is not None:
                    world, result = self.policy.apply(world, selected)
                    self.events.append(
                        SimulationEvent(
                            f"{selected.action_id}:result",
                            simulation.simulation_id,
                            agent.agent_id,
                            "action_result",
                            {
                                "round": round_number,
                                "action": selected.action_type,
                                "applied": result.applied,
                                "changes": dict(result.changes),
                                "reason": result.reason,
                            },
                            _now(),
                        )
                    )
        return LocalSimulation(
            simulation.simulation_id,
            simulation.project_id,
            simulation.graph_id,
            simulation.max_rounds,
            "completed",
            simulation.max_rounds,
        )

    @staticmethod
    def _proposals(
        agent: SimulationAgent, observation: SimulationObservation
    ) -> tuple[SimulationActionProposal, ...]:
        proposals = agent.traits.get("action_proposals", ())
        if not isinstance(proposals, (tuple, list)):
            return (
                SimulationActionProposal(
                    f"{agent.agent_id}:{observation.round_number}:observe",
                    agent.agent_id,
                    "observe",
                ),
            )
        result = []
        for index, item in enumerate(proposals):
            if not isinstance(item, Mapping):
                continue
            result.append(
                SimulationActionProposal(
                    f"{agent.agent_id}:{observation.round_number}:{index}",
                    agent.agent_id,
                    " ".join(str(item.get("action_type", "")).split()),
                    item.get("target"),
                    item.get("parameters", {}),
                    str(item.get("rationale", "")),
                )
            )
        return tuple(result) or (
            SimulationActionProposal(
                f"{agent.agent_id}:{observation.round_number}:observe", agent.agent_id, "observe"
            ),
        )


__all__ = [
    "DeterministicSimulationEngine",
    "LocalSimulation",
    "LocalSimulationEngine",
    "SimulationAgent",
    "SimulationEvent",
    "SimulationEventStore",
]
