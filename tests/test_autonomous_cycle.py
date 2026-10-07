from __future__ import annotations

import sqlite3
import threading

from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.agent_orchestrator import DEFAULT_AGENT_SPECS, LeadAgent
from ryzhuk_os.autonomous_cycle import AutonomousCyclePolicy, AutonomousDevelopmentLoop
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.context_broker import ContextBroker
from ryzhuk_os.dynamic_workflow import DynamicWorkflow, WorkflowAction, WorkflowSignal
from ryzhuk_os.execution_engine import AgentExecutionResult, ExecutionEngine, ExecutionPolicy
from ryzhuk_os.long_running_runtime import LongRunningRuntime
from ryzhuk_os.model_gateway import Gateway
from ryzhuk_os.work_orders import WorkOrderEngine


class GoodExecutor:
    def execute(self, *, prompt, routing):
        return AgentExecutionResult(
            summary="done",
            artifact_refs=("artifact://result",),
            token_spent=10,
            quality=0.95,
            provider=routing.provider,
            model_id=routing.chosen_id,
        )


def make_engine(executor=None):
    db = sqlite3.connect(":memory:", check_same_thread=False)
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
        executor=executor or GoodExecutor(),
        gateway=Gateway(environ={}),
        policy=ExecutionPolicy(max_parallel=1),
    )
    return orders, lead, engine


def test_retry_does_not_depend_on_failed_source():
    orders, _, _ = make_engine()
    source = orders.create(
        project_id="p",
        title="failed task",
        objective="do task",
        assigned_agent="code-specialist",
    )
    orders.fail(source.id)
    workflow = DynamicWorkflow(orders)
    plan = workflow.apply(
        WorkflowSignal(
            work_order_id=source.id,
            action=WorkflowAction.RETRY,
            follow_up_objectives=("retry task",),
        ),
        project_id="p",
        agent_selector=lambda _: "code-specialist",
    )
    retry = orders.get(plan.created_work_order_ids[0])
    assert retry.dependencies == ()
    assert retry.parent_id == source.id
    assert retry.state == "assigned"


def test_autonomous_loop_reviews_low_quality():
    orders, _, engine = make_engine()
    order = orders.create(
        project_id="p",
        title="quality task",
        objective="implement task",
        assigned_agent="code-specialist",
    )

    class LowQualityExecutor:
        def execute(self, *, prompt, routing):
            return AgentExecutionResult(
                summary="weak",
                artifact_refs=("artifact://weak",),
                quality=0.4,
                provider=routing.provider,
                model_id=routing.chosen_id,
            )

    engine.executor = LowQualityExecutor()
    workflow = DynamicWorkflow(orders)
    result = AutonomousDevelopmentLoop(
        engine=engine,
        workflow=workflow,
        policy=AutonomousCyclePolicy(max_cycles=2, min_quality=0.8),
    ).run(mission_id="m1", project_id="p")

    assert order.id in {record.work_order_id for record in result.records}
    children = [x for x in orders.list("p") if x.parent_id == order.id]
    assert children
    assert children[0].assigned_agent == "review-specialist"


def test_autonomous_loop_completes_good_work():
    orders, _, engine = make_engine()
    orders.create(
        project_id="p",
        title="good task",
        objective="implement task",
        assigned_agent="code-specialist",
    )
    result = AutonomousDevelopmentLoop(
        engine=engine,
        workflow=DynamicWorkflow(orders),
        policy=AutonomousCyclePolicy(max_cycles=2),
    ).run(mission_id="m1", project_id="p")
    assert result.terminal is True
    assert result.reason == "mission reached terminal frontier"
