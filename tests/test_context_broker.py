from __future__ import annotations

import sqlite3
import threading

from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.context_broker import ContextBroker, ContextRequest
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.work_orders import WorkOrderEngine


def repo():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    return ContractRepository(db, threading.RLock())


def test_broker_returns_targeted_work_order_context():
    repository = repo()
    bus = AgentMessageBus(repository)
    engine = WorkOrderEngine(repository, bus)
    order = engine.create(
        project_id="p1",
        title="Build router",
        objective="Implement structured routing",
        acceptance_criteria=("tests pass",),
    )
    broker = ContextBroker(repository, bus)
    result = broker.request(
        ContextRequest(
            requester="agent-a",
            task_id=order.id,
            need="where is the task and what is its objective",
            allowed_sources=("work_orders",),
            max_answer_tokens=100,
        )
    )
    assert order.title in result.answer
    assert order.id in result.refs[0]
    pending = bus.pending("agent-a", task_id=order.id)
    assert any(message.type == "context_answer" for message in pending)


def test_broker_respects_token_budget():
    repository = repo()
    bus = AgentMessageBus(repository)
    engine = WorkOrderEngine(repository, bus)
    order = engine.create(project_id="p1", title="A", objective="A very long objective " * 50)
    broker = ContextBroker(repository, bus)
    result = broker.request(
        ContextRequest(
            requester="agent-a",
            task_id=order.id,
            need="objective",
            allowed_sources=("work_orders",),
            max_answer_tokens=10,
        )
    )
    assert result.estimated_tokens <= 10


def test_repository_index_source(tmp_path):
    from ryzhuk_os.repo_index import RepoIndex

    repository = repo()
    bus = AgentMessageBus(repository)

    (tmp_path / "agent.py").write_text("class ContextAgent:\n    pass\n", encoding="utf-8")
    index = RepoIndex(tmp_path)
    index.build()
    broker = ContextBroker(repository, bus, repo_index=index)
    answer = broker.request(
        ContextRequest(
            requester="agent-a",
            need="ContextAgent class",
            project_id="project-1",
            allowed_sources=("repository",),
        )
    )
    assert "agent.py:1" in answer.answer
