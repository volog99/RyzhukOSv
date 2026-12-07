from __future__ import annotations

import sqlite3
import threading

from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.agent_orchestrator import DEFAULT_AGENT_SPECS, LeadAgent
from ryzhuk_os.context_broker import ContextBroker
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.execution_engine import AgentExecutionResult, ExecutionEngine, ExecutionPolicy
from ryzhuk_os.long_running_runtime import LongRunningRuntime
from ryzhuk_os.model_gateway import Gateway
from ryzhuk_os.scheduler import DependencyScheduler
from ryzhuk_os.work_orders import WorkOrderEngine


class FakeExecutor:
    def execute(self, *, prompt, routing):
        return AgentExecutionResult(
            summary="done",
            artifact_refs=("artifact://result",),
            token_spent=42,
            provider=routing.provider,
            model_id=routing.chosen_id,
        )


def make_engine():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    repo = ContractRepository(db, threading.RLock())
    bus = AgentMessageBus(repo)
    orders = WorkOrderEngine(repo, bus)
    lead = LeadAgent(
        work_orders=orders, bus=bus, context=ContextBroker(repo, bus), agents=DEFAULT_AGENT_SPECS
    )
    return orders, lead


def test_scheduler_waits_for_dependencies():
    orders, _ = make_engine()
    first = orders.create(project_id="p", title="first", objective="implement first")
    second = orders.create(
        project_id="p", title="second", objective="implement second", dependencies=(first.id,)
    )
    scheduler = DependencyScheduler(orders, max_parallel=2)
    assert scheduler.snapshot("p").runnable == (first.id,)
    orders.assign(first.id, "code-specialist")
    orders.complete(first.id)
    assert scheduler.snapshot("p").runnable == (second.id,)


def test_execution_engine_checkpoints_and_completes():
    orders, lead = make_engine()
    order = orders.create(
        project_id="p",
        title="code task",
        objective="implement code",
        assigned_agent="code-specialist",
    )
    engine = ExecutionEngine(
        lead=lead,
        work_orders=orders,
        runtime=LongRunningRuntime(),
        executor=FakeExecutor(),
        gateway=Gateway(environ={"OPENAI_API_KEY": "test-only", "GOOGLE_API_KEY": "test-only"}),
        policy=ExecutionPolicy(max_parallel=1),
    )
    records = engine.run_once(mission_id="m1", project_id="p")
    assert records[0].state == "completed"
    assert orders.get(order.id).state == "completed"


def test_scheduler_capacity_is_bounded():
    orders, _ = make_engine()
    ids = tuple(
        orders.create(project_id="p", title=f"task{i}", objective="implement x").id
        for i in range(3)
    )
    batch = DependencyScheduler(orders, max_parallel=2).snapshot("p")
    assert len(batch.runnable) == 2
    assert set(batch.runnable) <= set(ids)
