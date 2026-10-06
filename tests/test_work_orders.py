from __future__ import annotations

import sqlite3
import threading

import pytest

from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.work_orders import WorkOrderEngine, WorkOrderError


def repo() -> ContractRepository:
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    return ContractRepository(db, threading.RLock())


def test_create_and_assign_publishes_task_assignment():
    repository = repo()
    bus = AgentMessageBus(repository)
    engine = WorkOrderEngine(repository, bus)
    order = engine.create(
        project_id="p1",
        title="Implement bus",
        objective="Implement the next integration",
        assigned_agent="agent-a",
        acceptance_criteria=("tests pass",),
    )
    assert order.state == "assigned"
    pending = bus.pending("agent-a", project_id="p1", task_id=order.id)
    assert len(pending) == 1
    assert pending[0].type == "task_assignment"
    assert pending[0].requested_action == order.objective


def test_dependencies_block_assignment_until_complete():
    repository = repo()
    bus = AgentMessageBus(repository)
    engine = WorkOrderEngine(repository, bus)
    first = engine.create(project_id="p1", title="A", objective="A")
    second = engine.create(
        project_id="p1", title="B", objective="B", dependencies=(first.id,)
    )
    with pytest.raises(WorkOrderError):
        engine.assign(second.id, "agent-b")
    engine.start(first.id)
    engine.complete(first.id)
    assigned = engine.assign(second.id, "agent-b")
    assert assigned.state == "assigned"


def test_revision_prevents_lost_update():
    repository = repo()
    bus = AgentMessageBus(repository)
    engine = WorkOrderEngine(repository, bus)
    order = engine.create(project_id="p1", title="A", objective="A")
    engine.start(order.id)
    with pytest.raises(Exception):
        repository.save(order, expected_revision=order.revision)
