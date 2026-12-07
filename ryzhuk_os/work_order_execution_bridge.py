"""Durable bridge from Work Orders to the governed Agent Execution Loop."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .agent_execution import AgentCycle, AgentExecutionLoop, AgentProposal
from .work_orders import WorkOrderEngine


@dataclass
class WorkOrderExecutionBridge:
    work_orders: WorkOrderEngine
    agent_loop: AgentExecutionLoop
    context_provider: Callable[[Any], dict[str, Any]] | None = None

    def prepare(self, work_order_id: str) -> AgentCycle:
        order = self.work_orders.get(work_order_id)
        if not order.assigned_agent:
            raise ValueError("work order must be assigned before execution")
        order = self.work_orders.start(work_order_id, expected=order)
        context = self.context_provider(order) if self.context_provider else {}
        proposal = AgentProposal(
            agent_id=order.assigned_agent,
            work_order_id=order.id,
            objective=order.objective,
            action=order.objective,
            target="local",
            budget_usd=order.budget_usd,
            risk_level="low",
            expected_result="; ".join(order.acceptance_criteria),
            context=context,
        )
        return self.agent_loop.prepare(proposal)

    def execute(self, work_order_id: str, adapter: Any) -> AgentCycle:
        cycle = self.prepare(work_order_id)
        result = self.agent_loop.execute(cycle, adapter)
        if result.status == "succeeded":
            self.work_orders.complete(work_order_id)
        elif result.status == "failed":
            self.work_orders.fail(work_order_id)
        elif result.status == "blocked":
            self.work_orders.block(work_order_id)
        return result
