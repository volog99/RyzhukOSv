from __future__ import annotations

import sqlite3
import threading

import pytest

from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.graph_engineering import GraphEngineer, GraphError
from ryzhuk_os.work_orders import WorkOrderEngine
from ryzhuk_os.dynamic_workflow import DynamicWorkflow, WorkflowAction, WorkflowSignal


def make_orders():
    db = sqlite3.connect(":memory:")
    repo = ContractRepository(db, threading.RLock())
    bus = AgentMessageBus(repo)
    return WorkOrderEngine(repo, bus)


def test_graph_layers_and_critical_path():
    orders = make_orders()
    a = orders.create(project_id="p", title="A", objective="A")
    b = orders.create(project_id="p", title="B", objective="B", dependencies=(a.id,))
    c = orders.create(project_id="p", title="C", objective="C", dependencies=(a.id,))
    d = orders.create(project_id="p", title="D", objective="D", dependencies=(b.id, c.id))
    graph = GraphEngineer(orders).build("p")
    assert graph.topological_layers()[0].work_order_ids == (a.id,)
    assert graph.critical_path() in ((a.id, b.id, d.id), (a.id, c.id, d.id))


def test_graph_rejects_missing_dependency():
    orders = make_orders()
    orders.create(project_id="p", title="bad", objective="bad", dependencies=("missing",))
    with pytest.raises(GraphError):
        GraphEngineer(orders).build("p")


def test_dynamic_workflow_creates_bounded_branches():
    orders = make_orders()
    source = orders.create(project_id="p", title="source", objective="source")
    signal = WorkflowSignal(
        source_work_order_id if False else source.id,
        WorkflowAction.BRANCH,
        follow_up_objectives=("one", "two", "three", "four", "five"),
    )
    plan = DynamicWorkflow(orders, max_branches_per_signal=2).apply(signal, project_id="p")
    assert len(plan.created_work_order_ids) == 2
    graph = GraphEngineer(orders).build("p")
    assert set(graph.dependents_of(source.id)) == set(plan.created_work_order_ids)
