"""Governed agent execution loop.

The loop composes existing Director/WorkOrder/Context/Model/Tool/Evaluation
components without replacing them. Every step is observable and execution is
performed only after an explicit proposal is authorized.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .execution_plane import ExecutionPlane, ExecutionRequest, ExecutionState


@dataclass(frozen=True)
class AgentProposal:
    agent_id: str
    work_order_id: str
    objective: str
    action: str
    model_id: str = ""
    connector_id: str = ""
    target: str = "local"
    budget_usd: float = 0.0
    risk_level: str = "low"
    expected_result: str = ""
    context: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentCycle:
    cycle_id: str
    proposal: AgentProposal
    stages: list[str] = field(default_factory=list)
    execution_id: str = ""
    result: dict[str, Any] = field(default_factory=dict)
    score: float | None = None
    status: str = "proposed"
    error: str = ""


class AgentExecutionLoop:
    def __init__(
        self,
        plane: ExecutionPlane,
        *,
        context_provider: Callable[[AgentProposal], dict[str, Any]] | None = None,
        evaluator: Callable[[AgentCycle], float] | None = None,
        memory_writer: Callable[[AgentCycle], None] | None = None,
        audit: Callable[[dict[str, Any]], None] | None = None,
    ):
        self.plane = plane
        self.context_provider = context_provider or (lambda p: p.context)
        self.evaluator = evaluator or (lambda _: 0.0)
        self.memory_writer = memory_writer
        self.audit = audit

    def prepare(self, proposal: AgentProposal) -> AgentCycle:
        c = AgentCycle("cycle_" + proposal.work_order_id, proposal)
        c.stages.append("proposal")
        c.stages.append("context")
        c.proposal = AgentProposal(
            **{**proposal.__dict__, "context": self.context_provider(proposal)}
        )
        c.stages.append("risk_assessment")
        self._emit(c)
        return c

    def execute(self, c: AgentCycle, adapter: Any) -> AgentCycle:
        req = ExecutionRequest(
            work_order_id=c.proposal.work_order_id,
            agent_id=c.proposal.agent_id,
            objective=c.proposal.objective,
            action=c.proposal.action,
            model_id=c.proposal.model_id,
            connector_id=c.proposal.connector_id,
            target=c.proposal.target,
            budget_usd=c.proposal.budget_usd,
            risk_level=c.proposal.risk_level,
            expected_result=c.proposal.expected_result,
            metadata=c.proposal.context,
        )
        rec = self.plane.submit(req)
        c.execution_id = rec.execution_id
        if rec.state is ExecutionState.BLOCKED:
            c.status = "blocked"
            c.error = rec.error
            return c
        c.stages.append("authorized")
        rec = self.plane.run(rec.execution_id, adapter)
        c.stages.append("execution")
        c.result = rec.result
        c.status = rec.state.value
        c.error = rec.error
        if rec.state is ExecutionState.SUCCEEDED:
            c.score = float(self.evaluator(c))
            c.stages += ["evaluation", "memory_write"]
            if self.memory_writer:
                self.memory_writer(c)
        self._emit(c)
        return c

    def _emit(self, c: AgentCycle) -> None:
        if self.audit:
            self.audit({"event": "agent.cycle", "cycle": c.__dict__})
