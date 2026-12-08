from ryzhuk_os.knowledge_memory import LocalKnowledgeMemory, KnowledgeEntity
from ryzhuk_os.mirofish_native import RyzhukSimulationDatasetBuilder
from ryzhuk_os.local_simulation_runtime import (
    DeterministicSimulationEngine,
    SimulationAgent,
    SimulationEventStore,
)


def test_local_runtime_consumes_derived_dataset_and_records_events():
    memory = LocalKnowledgeMemory()
    memory.add_episode(episode_id="ep", source_ref="doc://x", content="private")
    memory.upsert_entity(KnowledgeEntity("e", "Acme", "company"))
    dataset = RyzhukSimulationDatasetBuilder(memory).build(project_id="p", graph_id="g")
    store = SimulationEventStore()
    engine = DeterministicSimulationEngine(store)
    created = engine.create(dataset, max_rounds=2)
    completed = engine.run(
        created, agents=(SimulationAgent("a1", "analyst"), SimulationAgent("a2", "observer"))
    )
    assert completed.status == "completed"
    assert completed.round_number == 2
    assert len(store.list(completed.simulation_id)) == 4
    assert "content" not in dataset.payload["episodes"][0]


def test_local_runtime_bounds_rounds_and_agents():
    memory = LocalKnowledgeMemory()
    dataset = RyzhukSimulationDatasetBuilder(memory).build(project_id="p", graph_id="g")
    engine = DeterministicSimulationEngine()
    try:
        engine.create(dataset, max_rounds=1001)
    except ValueError:
        pass
    else:
        raise AssertionError("round bound must be enforced")
    simulation = engine.create(dataset, max_rounds=1)
    try:
        engine.run(simulation, agents=())
    except ValueError:
        pass
    else:
        raise AssertionError("empty agent set must be rejected")
