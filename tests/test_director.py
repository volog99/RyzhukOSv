from __future__ import annotations

import sqlite3
import threading

import pytest

from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.context_broker import ContextBroker
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.director import Director, DirectorError, WorkProposal
from ryzhuk_os.work_orders import WorkOrderEngine


def repo():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    return ContractRepository(db, threading.RLock())


def director():
    r = repo()
    b = AgentMessageBus(r)
    return r, Director(r, WorkOrderEngine(r, b), ContextBroker(r, b)), b


def test_director_creates_dependency_graph_before_assignment():
    r, d, b = director()
    plan = d.create_plan(
        project_id="p1",
        objective="Build feature",
        proposals=(
            WorkProposal(
                "design", "Design", "Design the feature", assigned_agent="architect"
            ),
            WorkProposal(
                "code",
                "Code",
                "Implement feature",
                depends_on=("design",),
                assigned_agent="coder",
            ),
        ),
    )
    assert len(plan.work_orders) == 2
    assert plan.work_orders[1].dependencies == (plan.work_orders[0].id,)
    assert len(b.pending("architect")) == 1
    assert len(b.pending("coder")) == 0


def test_director_rejects_cycles():
    _, d, _ = director()
    with pytest.raises(DirectorError):
        d.create_plan(
            project_id="p1",
            objective="bad",
            proposals=(
                WorkProposal("a", "A", "A", depends_on=("b",)),
                WorkProposal("b", "B", "B", depends_on=("a",)),
            ),
        )


def test_director_rejects_unknown_dependency():
    _, d, _ = director()
    with pytest.raises(DirectorError):
        d.create_plan(
            project_id="p1",
            objective="bad",
            proposals=(WorkProposal("a", "A", "A", depends_on=("missing",)),),
        )
