from ryzhuk_os.knowledge_memory import LocalKnowledgeMemory
from ryzhuk_os.local_simulation_runtime import (
    DeterministicSimulationEngine,
    SimulationAgent,
    SimulationEventStore,
)
from ryzhuk_os.mirofish_native import RyzhukSimulationDatasetBuilder
from ryzhuk_os.simulation_world import SimulationPolicy


def dataset():
    return RyzhukSimulationDatasetBuilder(LocalKnowledgeMemory()).build(
        project_id="p", graph_id="g"
    )


def test_bounded_world_records_observation_and_action_events():
    store = SimulationEventStore()
    engine = DeterministicSimulationEngine(store)
    sim = engine.create(dataset(), max_rounds=2)
    agent = SimulationAgent(
        "a1",
        "analyst",
        {
            "action_proposals": (
                {"action_type": "set_state", "parameters": {"key": "signal", "value": "yes"}},
                {"action_type": "forbidden"},
            )
        },
    )
    done = engine.run(sim, agents=(agent,))
    events = store.list(done.simulation_id)
    assert done.status == "completed"
    assert [e.event_type for e in events] == [
        "observation",
        "action_result",
        "observation",
        "action_result",
    ]
    assert events[1].payload["changes"] == {"signal": "yes"}


def test_policy_rejects_unapproved_actions():
    policy = SimulationPolicy(("observe",))
    engine = DeterministicSimulationEngine(policy=policy)
    sim = engine.create(dataset(), max_rounds=1)
    done = engine.run(
        sim,
        agents=(
            SimulationAgent(
                "a",
                "x",
                {
                    "action_proposals": (
                        {"action_type": "set_state", "parameters": {"key": "x", "value": 1}},
                    )
                },
            ),
        ),
    )
    assert done.status == "completed"
    assert engine.events.list(done.simulation_id)[0].event_type == "observation"


def test_event_sequence_is_deterministic():
    store = SimulationEventStore()
    engine = DeterministicSimulationEngine(store)
    sim = engine.create(dataset(), max_rounds=1)
    engine.run(sim, agents=(SimulationAgent("a", "x"), SimulationAgent("b", "y")))
    assert [e.event_type for e in store.list(sim.simulation_id)] == ["observation", "observation"]
