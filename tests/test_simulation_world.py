from ryzhuk_os.local_simulation_runtime import DeterministicSimulationEngine, SimulationAgent, SimulationEventStore
from ryzhuk_os.mirofish_native import SimulationDataset
from ryzhuk_os.simulation_world import (
    DeterministicActionSelector,
    SimulationPolicy,
    SimulationWorldEngine,
)


def dataset():
    return SimulationDataset("p", "g", {"entities": [{"id": "e1"}]})


def test_world_engine_applies_bounded_actions_and_evidence():
    events = SimulationEventStore()
    engine = DeterministicSimulationEngine(events)
    sim = engine.create(dataset(), max_rounds=2)
    world_engine = SimulationWorldEngine(events=events)
    world = world_engine.create_world(dataset())
    agents = (
        __import__("ryzhuk_os.local_simulation_runtime", fromlist=["SimulationAgent"]).SimulationAgent(
            "b", "observer", {"action_type": "observe"}
        ),
        __import__("ryzhuk_os.local_simulation_runtime", fromlist=["SimulationAgent"]).SimulationAgent(
            "a", "writer", {"action_type": "set_state", "state_key": "last_actor", "state_value": "a"}
        ),
    )
    completed, final_world, evidence = world_engine.run(sim, world, agents=agents)
    assert completed.status == "completed"
    assert completed.round_number == 2
    assert evidence.event_count == 4
    assert evidence.confidence == 1.0
    assert final_world.round_number == 2
    assert any(e.event_type == "action_applied" for e in events.list(sim.simulation_id))


def test_world_engine_rejects_unsupported_actions():
    class BadSelector:
        def propose(self, agent, observation, *, round_number):
            from ryzhuk_os.simulation_world import SimulationActionProposal
            return (SimulationActionProposal(f"x-{round_number}", agent.agent_id, "delete_world"),)
    events = SimulationEventStore()
    runtime = DeterministicSimulationEngine(events)
    sim = runtime.create(dataset(), max_rounds=1)
    world_engine = SimulationWorldEngine(
        events=events, selector=BadSelector(), policy=SimulationPolicy(allowed_actions=("observe",))
    )
    world = world_engine.create_world(dataset())
    agent = SimulationAgent("a", "test")
    completed, _, evidence = world_engine.run(sim, world, agents=(agent,))
    assert completed.status == "completed"
    assert evidence.event_count == 1
    assert events.list(sim.simulation_id)[0].event_type == "action_rejected"


def test_world_engine_bounds_agents_and_rounds():
    events = SimulationEventStore()
    runtime = DeterministicSimulationEngine(events)
    sim = runtime.create(dataset(), max_rounds=1)
    world_engine = SimulationWorldEngine(events=events, policy=SimulationPolicy(max_agents=1))
    world = world_engine.create_world(dataset())
    agents = (SimulationAgent("a", "x"), SimulationAgent("b", "x"))
    try:
        world_engine.run(sim, world, agents=agents)
    except ValueError as exc:
        assert "agent count" in str(exc)
    else:
        raise AssertionError("expected agent bound")


def test_dataset_contract_is_derived_only():
    assert dataset().includes_source_content is False
