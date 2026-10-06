from __future__ import annotations

import sqlite3
import threading

from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.governed_runtime import GovernedAgentRuntime


def _repo() -> ContractRepository:
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    return ContractRepository(db, threading.RLock())


class Adapter:
    def execute(self, request):
        return {"ok": True, "score": 9.0, "ms": 20, "costUsd": 0.001}


def test_governed_runtime_executes_scores_remembers_and_traces() -> None:
    runtime = GovernedAgentRuntime(_repo(), authorize=lambda request: True)
    order = runtime.work_orders.create(
        project_id="p1",
        title="Implement",
        objective="Implement governed path",
        acceptance_criteria=("done",),
        budget_usd=1.0,
    )
    runtime.work_orders.assign(order.id, "agent-1")

    prepared = runtime.prepare(order.id)
    assert prepared.agent_id == "agent-1"
    assert prepared.route_allowed is True
    assert prepared.context["refs"]

    cycle = runtime.execute(order.id, Adapter())
    assert cycle.status == "succeeded"
    assert cycle.score is not None
    assert runtime.work_orders.get(order.id).state == "completed"

    memories = runtime.memory.snapshot()
    assert len(memories) == 1
    assert memories[0]["source"] == "agent-execution"

    trace = runtime.observability.trace(order.id)
    assert any(event.action == "execute.requested" for event in trace)
    assert any(event.action == "execute.finished" for event in trace)


def test_governed_runtime_denied_execution_blocks_work_order() -> None:
    runtime = GovernedAgentRuntime(_repo(), authorize=lambda request: False)
    order = runtime.work_orders.create(
        project_id="p2",
        title="Denied",
        objective="Do not execute",
    )
    runtime.work_orders.assign(order.id, "agent-2")

    cycle = runtime.execute(order.id, Adapter())
    assert cycle.status == "blocked"
    assert runtime.work_orders.get(order.id).state == "blocked"
    assert runtime.memory.snapshot() == []
