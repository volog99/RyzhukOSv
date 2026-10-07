from dataclasses import dataclass

from ryzhuk_os.dynamic_workflow import DynamicWorkflow
from ryzhuk_os.mirofish_workflow import (
    MiroFishWorkflowBridge,
    MiroFishWorkflowPolicy,
    SimulationEvidence,
)


@dataclass
class FakeSimulation:
    simulation_id: str
    raw: dict


class FakeMiroFish:
    def __init__(self):
        self.status_calls = 0

    def create_simulation(self, **kwargs):
        return FakeSimulation("sim_1", {"status": "created"})

    def start_simulation(self, **kwargs):
        return {"success": True}

    def simulation_status(self, simulation_id):
        self.status_calls += 1
        if self.status_calls < 2:
            return {"success": True, "data": {"status": "running"}}
        return {"success": True, "data": {"status": "completed"}}

    def generate_report(self, simulation_id):
        return {"success": True, "data": {"confidence": 0.9, "summary": "evidence"}}


def test_bridge_collects_bounded_simulation_evidence():
    tool = FakeMiroFish()
    bridge = MiroFishWorkflowBridge(
        tool,
        workflow=object(),  # collection path does not use workflow
        policy=MiroFishWorkflowPolicy(max_rounds=10, max_polls=3, poll_interval_seconds=0),
    )
    evidence = bridge.simulate_and_collect(
        project_id="p",
        graph_id="g",
        max_rounds=5,
    )
    assert isinstance(evidence, SimulationEvidence)
    assert evidence.simulation_id == "sim_1"
    assert evidence.confidence == 0.9
    assert evidence.report["data"]["summary"] == "evidence"


def test_low_confidence_emits_review_signal():
    captured = {}

    class FakeWorkflow:
        def apply(self, signal, **kwargs):
            captured["signal"] = signal
            return "plan"

    bridge = MiroFishWorkflowBridge(
        FakeMiroFish(),
        FakeWorkflow(),
        policy=MiroFishWorkflowPolicy(min_confidence=0.8),
    )
    evidence = SimulationEvidence(
        simulation_id="sim_1",
        status="completed",
        report={"data": {"confidence": 0.4}},
        confidence=0.4,
    )
    result = bridge.apply_evidence(
        evidence,
        work_order_id="wo_1",
        project_id="p",
        follow_up_objectives=("run a second scenario", "compare alternatives"),
    )
    assert result == "plan"
    assert captured["signal"].action.value == "review"
    assert captured["signal"].follow_up_objectives == (
        "run a second scenario",
        "compare alternatives",
    )


def test_high_confidence_does_not_spawn_followups():
    captured = {}

    class FakeWorkflow:
        def apply(self, signal, **kwargs):
            captured["signal"] = signal
            return "plan"

    bridge = MiroFishWorkflowBridge(
        FakeMiroFish(),
        FakeWorkflow(),
        policy=MiroFishWorkflowPolicy(min_confidence=0.8),
    )
    evidence = SimulationEvidence("sim_1", "completed", {}, 0.95)
    bridge.apply_evidence(
        evidence,
        work_order_id="wo_1",
        project_id="p",
        follow_up_objectives=("should not be created",),
    )
    assert captured["signal"].action.value == "continue"
    assert captured["signal"].follow_up_objectives == ()
