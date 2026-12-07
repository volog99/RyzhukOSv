import sqlite3
import threading

from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.agent_orchestrator import DEFAULT_AGENT_SPECS, LeadAgent
from ryzhuk_os.autonomous_cycle import AutonomousWorkCycle, CyclePolicy, ReviewOutcome
from ryzhuk_os.context_broker import ContextBroker
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.execution_engine import AgentExecutionResult, ExecutionEngine, ExecutionPolicy
from ryzhuk_os.long_running_runtime import LongRunningRuntime
from ryzhuk_os.model_gateway import Gateway
from ryzhuk_os.work_orders import WorkOrderEngine


class FakeExecutor:
    def execute(self, *, prompt, routing):
        return AgentExecutionResult(
            summary="implemented",
            artifact_refs=("artifact://result",),
            provider=routing.provider,
            model_id=routing.chosen_id,
        )


def make_engine():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    repo = ContractRepository(db, threading.RLock())
    bus = AgentMessageBus(repo)
    orders = WorkOrderEngine(repo, bus)
    lead = LeadAgent(
        work_orders=orders,
        bus=bus,
        context=ContextBroker(repo, bus),
        agents=DEFAULT_AGENT_SPECS,
    )
    engine = ExecutionEngine(
        lead=lead,
        work_orders=orders,
        runtime=LongRunningRuntime(),
        executor=FakeExecutor(),
        gateway=Gateway(environ={"OPENAI_API_KEY": "test-only", "GOOGLE_API_KEY": "test-only"}),
        policy=ExecutionPolicy(max_parallel=1),
    )
    return orders, engine


def test_rejected_review_creates_correction_order():
    orders, engine = make_engine()
    original = orders.create(
        project_id="p",
        title="build feature",
        objective="implement feature",
        assigned_agent="code-specialist",
    )
    cycle = AutonomousWorkCycle(
        engine=engine,
        work_orders=orders,
        reviewer=lambda record: ReviewOutcome(False, ("missing regression test",)),
        policy=CyclePolicy(max_corrections=1),
    )
    events = cycle.run(mission_id="m1", project_id="p", max_cycles=3)
    corrections = [e for e in events if e.event == "correction_created"]
    assert corrections
    assert orders.get(original.id).state == "completed"
    correction = orders.get(corrections[0].created_work_order_id)
    assert correction.dependencies == (original.id,)


def test_approved_review_closes_cycle():
    orders, engine = make_engine()
    order = orders.create(
        project_id="p",
        title="build feature",
        objective="implement feature",
        assigned_agent="code-specialist",
    )
    cycle = AutonomousWorkCycle(
        engine=engine,
        work_orders=orders,
        reviewer=lambda record: ReviewOutcome(True, score=0.95),
    )
    events = cycle.run(mission_id="m1", project_id="p", max_cycles=2)
    assert any(e.event == "review_approved" for e in events)
    assert orders.get(order.id).state == "completed"
