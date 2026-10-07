"""Bridge local simulation evidence into Dynamic Workflow.

The bridge is evidence-only: simulations can recommend CONTINUE or REVIEW, but
DynamicWorkflow remains the only component allowed to mutate workflow state.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .dynamic_workflow import DynamicPlan, DynamicWorkflow, WorkflowAction, WorkflowSignal
from .local_simulation_runtime import LocalSimulation, SimulationAgent
from .mirofish_native import RyzhukSimulationDatasetBuilder
from .simulation_world import SimulationEvidence, SimulationWorldEngine


@dataclass(frozen=True)
class LocalSimulationWorkflowPolicy:
    min_confidence: float = 0.65
    max_rounds: int = 40

    def __post_init__(self) -> None:
        if not 0.0 <= self.min_confidence <= 1.0:
            raise ValueError("min_confidence must be between 0 and 1")
        if self.max_rounds < 1:
            raise ValueError("max_rounds must be positive")


class LocalSimulationWorkflowBridge:
    def __init__(
        self,
        workflow: DynamicWorkflow,
        dataset_builder: RyzhukSimulationDatasetBuilder,
        engine: SimulationWorldEngine,
        *,
        policy: LocalSimulationWorkflowPolicy | None = None,
    ) -> None:
        self.workflow = workflow
        self.dataset_builder = dataset_builder
        self.engine = engine
        self.policy = policy or LocalSimulationWorkflowPolicy()

    def simulate_and_apply(
        self,
        *,
        project_id: str,
        graph_id: str,
        agents: tuple[SimulationAgent, ...],
        work_order_id: str,
        follow_up_objectives: tuple[str, ...],
        initial_state: dict[str, object] | None = None,
        max_rounds: int | None = None,
        requested_capabilities: tuple[str, ...] = ("deep-research",),
        acceptance_criteria: tuple[str, ...] = (),
        agent_selector: Callable[[str], str] | None = None,
    ) -> DynamicPlan:
        rounds = self.policy.max_rounds if max_rounds is None else max_rounds
        if rounds < 1 or rounds > self.policy.max_rounds:
            raise ValueError("requested rounds exceed workflow policy")
        dataset = self.dataset_builder.build(project_id=project_id, graph_id=graph_id)
        simulation = self.engine.events
        del simulation
        local = __import__("ryzhuk_os.local_simulation_runtime", fromlist=["DeterministicSimulationEngine"]).DeterministicSimulationEngine(self.engine.events).create(
            dataset, max_rounds=rounds
        )
        world = self.engine.create_world(dataset, initial_state=initial_state)
        completed, _, evidence = self.engine.run(local, world, agents=agents)
        return self.apply_evidence(
            evidence,
            work_order_id=work_order_id,
            project_id=project_id,
            follow_up_objectives=follow_up_objectives,
            requested_capabilities=requested_capabilities,
            acceptance_criteria=acceptance_criteria,
            agent_selector=agent_selector,
        )

    def apply_evidence(
        self,
        evidence: SimulationEvidence,
        *,
        work_order_id: str,
        project_id: str,
        follow_up_objectives: tuple[str, ...],
        requested_capabilities: tuple[str, ...] = ("deep-research",),
        acceptance_criteria: tuple[str, ...] = (),
        min_confidence: float | None = None,
        agent_selector: Callable[[str], str] | None = None,
    ) -> DynamicPlan:
        threshold = self.policy.min_confidence if min_confidence is None else min_confidence
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("min_confidence must be between 0 and 1")
        action = WorkflowAction.CONTINUE if evidence.confidence >= threshold else WorkflowAction.REVIEW
        signal = WorkflowSignal(
            work_order_id=work_order_id,
            action=action,
            reason=f"local simulation confidence={evidence.confidence:.3f}; simulation={evidence.simulation_id}",
            confidence=evidence.confidence,
            requested_capabilities=requested_capabilities,
            follow_up_objectives=follow_up_objectives if action is WorkflowAction.REVIEW else (),
            acceptance_criteria=acceptance_criteria,
        )
        return self.workflow.apply(signal, project_id=project_id, agent_selector=agent_selector)


__all__ = ["LocalSimulationWorkflowBridge", "LocalSimulationWorkflowPolicy"]
