from ryzhuk_os.agent_world_simulation import DeterministicActionPolicy, LocalAgentWorldSimulator
from ryzhuk_os.knowledge_memory import KnowledgeEntity, LocalKnowledgeMemory
from ryzhuk_os.local_simulation_runtime import (
    DeterministicSimulationEngine,
    SimulationAgent,
    SimulationEventStore,
)
from ryzhuk_os.mirofish_native import RyzhukSimulationDatasetBuilder


def _dataset():
    memory = LocalKnowledgeMemory()
    memory.add_episode(episode_id="ep", source_ref="doc://private", content="private")
    memory.upsert_entity(KnowledgeEntity("e1", "Acme", "company"))
    return RyzhukSimulationDatasetBuilder(memory).build(project_id="p", graph_id="g")


def test_agent_world_runs_bounded_actions_and_produces_evidence():
    dataset = _dataset()
    events = SimulationEventStore()
    runtime = DeterministicSimulationEngine(events)
    simulation = runtime.create(dataset, max_rounds=2)
    world = LocalAgentWorldSimulator(events, max_events_per_round=2)
    initial = world.create_world(dataset, initial_state={"signal": "x"})
    final, evidence = world.run(
        simulation,
        initial,
        agents=(SimulationAgent("a1", "analyst"), SimulationAgent("a2", "observer")),
        allowed_actions=("observe",),
        policy=DeterministicActionPolicy(),
    )
    assert final.round_number == 2
    assert evidence.event_count == 4
    assert evidence.accepted_actions == 4
    assert evidence.confidence == 1.0
    assert final.state["last_action"].startswith("a2:2")


def test_agent_world_does_not_export_source_content():
    dataset = _dataset()
    assert "content" not in dataset.payload["episodes"][0]
    engine = DeterministicSimulationEngine()
    sim = engine.create(dataset, max_rounds=1)
    simulator = LocalAgentWorldSimulator()
    world = simulator.create_world(dataset)
    _, evidence = simulator.run(
        sim,
        world,
        agents=(SimulationAgent("a1", "analyst"),),
        allowed_actions=("observe",),
        policy=DeterministicActionPolicy(),
    )
    assert evidence.outcome["world_state"]["entity_count"] == 1


def test_agent_world_rejects_empty_action_allowlist():
    dataset = _dataset()
    simulator = LocalAgentWorldSimulator(max_events_per_round=1)
    simulation = DeterministicSimulationEngine().create(dataset, max_rounds=1)
    world = simulator.create_world(dataset)
    try:
        simulator.run(
            simulation,
            world,
            agents=(SimulationAgent("a1", "analyst"),),
            allowed_actions=(),
            policy=DeterministicActionPolicy(),
        )
    except ValueError:
        pass
    else:
        raise AssertionError("empty action allowlist must be rejected")
