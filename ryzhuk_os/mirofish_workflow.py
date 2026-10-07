"""MiroFish-to-workflow bridge.

MiroFish remains an external simulation engine. This module converts its
bounded outputs into structured evidence and workflow signals; it never lets
the simulator mutate the Ryzhuk OS graph or make the final decision.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .dynamic_workflow import DynamicPlan, DynamicWorkflow, WorkflowAction, WorkflowSignal
from .mirofish_tool import MiroFishTool, MiroFishError


@dataclass(frozen=True)
class SimulationEvidence:
    simulation_id: str
    status: str
    report: Mapping[str, Any]
    confidence: float
    source: str = "mirofish"


@dataclass(frozen=True)
class MiroFishWorkflowPolicy:
    max_rounds: int = 40
    max_polls: int = 20
    poll_interval_seconds: float = 1.0
    min_confidence: float = 0.65

    def __post_init__(self) -> None:
        if self.max_rounds < 1 or self.max_polls < 1:
            raise ValueError("simulation limits must be positive")
        if self.poll_interval_seconds < 0:
            raise ValueError("poll interval cannot be negative")
        if not 0.0 <= self.min_confidence <= 1.0:
            raise ValueError("min_confidence must be between 0 and 1")


class MiroFishWorkflowBridge:
    """Runs bounded simulations and turns their evidence into Work Orders."""

    TERMINAL_STATUSES = {"completed", "stopped", "failed", "error"}

    def __init__(
        self,
        tool: MiroFishTool,
        workflow: DynamicWorkflow,
        *,
        policy: MiroFishWorkflowPolicy | None = None,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.tool = tool
        self.workflow = workflow
        self.policy = policy or MiroFishWorkflowPolicy()
        self._sleep = sleeper

    def simulate_and_collect(
        self,
        *,
        project_id: str,
        graph_id: str,
        max_rounds: int | None = None,
        platform: str = "parallel",
    ) -> SimulationEvidence:
        rounds = self.policy.max_rounds if max_rounds is None else max_rounds
        if rounds > self.policy.max_rounds:
            raise ValueError("requested rounds exceed workflow policy")

        simulation = self.tool.create_simulation(
            project_id=project_id,
            graph_id=graph_id,
        )
        self.tool.start_simulation(
            simulation_id=simulation.simulation_id,
            platform=platform,
            max_rounds=rounds,
        )

        status: Mapping[str, Any] = simulation.raw
        for _ in range(self.policy.max_polls):
            status = self.tool.simulation_status(simulation.simulation_id)
            state = self._status_value(status)
            if state in self.TERMINAL_STATUSES:
                break
            if self.policy.poll_interval_seconds:
                self._sleep(self.policy.poll_interval_seconds)

        state = self._status_value(status)
        if state not in self.TERMINAL_STATUSES:
            raise MiroFishError("MiroFish simulation polling budget exhausted")
        if state in {"failed", "error"}:
            raise MiroFishError("MiroFish simulation failed")

        report = self.tool.generate_report(simulation.simulation_id)
        confidence = self._confidence(report)
        return SimulationEvidence(
            simulation_id=simulation.simulation_id,
            status=state,
            report=report,
            confidence=confidence,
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
        threshold = (
            self.policy.min_confidence
            if min_confidence is None
            else min_confidence
        )
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("min_confidence must be between 0 and 1")

        action = (
            WorkflowAction.CONTINUE
            if evidence.confidence >= threshold
            else WorkflowAction.REVIEW
        )
        reason = (
            f"MiroFish evidence confidence={evidence.confidence:.3f}; "
            f"simulation={evidence.simulation_id}"
        )
        signal = WorkflowSignal(
            work_order_id=work_order_id,
            action=action,
            reason=reason,
            confidence=evidence.confidence,
            requested_capabilities=requested_capabilities,
            follow_up_objectives=follow_up_objectives if action is WorkflowAction.REVIEW else (),
            acceptance_criteria=acceptance_criteria,
        )
        return self.workflow.apply(
            signal,
            project_id=project_id,
            agent_selector=agent_selector,
        )

    @staticmethod
    def _status_value(payload: Mapping[str, Any]) -> str:
        data = payload.get("data")
        if isinstance(data, Mapping):
            value = data.get("status")
            if value is not None:
                return str(value).lower()
        for key in ("status", "state"):
            value = payload.get(key)
            if value is not None:
                return str(value).lower()
        return ""

    @staticmethod
    def _confidence(payload: Mapping[str, Any]) -> float:
        candidates: list[Any] = [payload.get("confidence")]
        data = payload.get("data")
        if isinstance(data, Mapping):
            candidates.append(data.get("confidence"))
            result = data.get("result")
            if isinstance(result, Mapping):
                candidates.append(result.get("confidence"))
        for value in candidates:
            if isinstance(value, (int, float)):
                return max(0.0, min(1.0, float(value)))
        return 0.0


__all__ = [
    "MiroFishWorkflowBridge",
    "MiroFishWorkflowPolicy",
    "SimulationEvidence",
]
