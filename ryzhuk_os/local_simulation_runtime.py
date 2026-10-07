"""Local simulation runtime boundary.

This is deliberately engine-agnostic: the runtime consumes only derived,
validated simulation datasets and records bounded agent events locally.
An external simulator can implement the same protocol during migration.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json, sqlite3
from typing import Any, Mapping, Protocol
from .mirofish_native import SimulationDataset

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
    """Small durable local event store; no source documents are required."""

    def __init__(self, path: str = ":memory:") -> None:
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.execute("""CREATE TABLE IF NOT EXISTS simulation_events (
            event_id TEXT PRIMARY KEY, simulation_id TEXT NOT NULL,
            agent_id TEXT NOT NULL, event_type TEXT NOT NULL,
            payload_json TEXT NOT NULL, created_at TEXT NOT NULL)""")
        self._db.execute("CREATE INDEX IF NOT EXISTS idx_sim_events ON simulation_events(simulation_id, created_at)")
        self._db.commit()

    def append(self, event: SimulationEvent) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO simulation_events VALUES (?, ?, ?, ?, ?, ?)",
            (event.event_id, event.simulation_id, event.agent_id, event.event_type,
             json.dumps(dict(event.payload), sort_keys=True), event.created_at))
        self._db.commit()

    def list(self, simulation_id: str) -> tuple[SimulationEvent, ...]:
        rows = self._db.execute(
            "SELECT * FROM simulation_events WHERE simulation_id=? ORDER BY created_at,event_id",
            (simulation_id,)).fetchall()
        return tuple(SimulationEvent(r["event_id"], r["simulation_id"], r["agent_id"],
            r["event_type"], json.loads(r["payload_json"]), r["created_at"]) for r in rows)

    def close(self) -> None:
        self._db.close()

class LocalSimulationEngine(Protocol):
    def create(self, dataset: SimulationDataset, *, max_rounds: int) -> LocalSimulation: ...
    def run(self, simulation: LocalSimulation, *, agents: tuple[SimulationAgent, ...]) -> LocalSimulation: ...

class DeterministicSimulationEngine:
    """Safe local baseline proving the runtime contract without an external service."""

    def __init__(self, events: SimulationEventStore | None = None) -> None:
        self.events = events or SimulationEventStore()

    def create(self, dataset: SimulationDataset, *, max_rounds: int) -> LocalSimulation:
        if max_rounds < 1 or max_rounds > 1000:
            raise ValueError("max_rounds must be between 1 and 1000")
        return LocalSimulation(
            simulation_id=f"{dataset.project_id}:{dataset.graph_id}",
            project_id=dataset.project_id, graph_id=dataset.graph_id,
            max_rounds=max_rounds)

    def run(self, simulation: LocalSimulation, *, agents: tuple[SimulationAgent, ...]) -> LocalSimulation:
        if not agents:
            raise ValueError("at least one simulation agent is required")
        for round_number in range(1, simulation.max_rounds + 1):
            for agent in agents:
                event_id = f"{simulation.simulation_id}:{round_number}:{agent.agent_id}"
                self.events.append(SimulationEvent(
                    event_id=event_id, simulation_id=simulation.simulation_id,
                    agent_id=agent.agent_id, event_type="agent_round",
                    payload={"round": round_number, "role": agent.role},
                    created_at=_now()))
        return LocalSimulation(
            simulation.simulation_id, simulation.project_id, simulation.graph_id,
            simulation.max_rounds, "completed", simulation.max_rounds)

__all__ = ["DeterministicSimulationEngine", "LocalSimulation", "LocalSimulationEngine",
           "SimulationAgent", "SimulationEvent", "SimulationEventStore"]
