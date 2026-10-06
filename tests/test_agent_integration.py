from __future__ import annotations

import sqlite3
import threading

from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.context_broker import ContextBroker
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.director import Director, WorkProposal
from ryzhuk_os.work_orders import WorkOrderEngine


def _repo() -> ContractRepository:
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    return ContractRepository(db, threading.RLock())


def test_director_to_agent_completion_end_to_end() -> None:
    repository = _repo()
    bus = AgentMessageBus(repository)
    work_orders = WorkOrderEngine(repository, bus)
    director = Director(repository, work_orders, ContextBroker(repository, bus))

    plan = director.create_plan(
        project_id="p-e2e",
        objective="Deliver a two-step feature",
        proposals=(
            WorkProposal(
                "design",
                "Design",
                "Design the feature",
                assigned_agent="architect",
                acceptance_criteria=("design artifact",),
            ),
            WorkProposal(
                "implementation",
                "Implementation",
                "Implement the feature",
                depends_on=("design",),
                assigned_agent="coder",
                acceptance_criteria=("tests pass",),
            ),
        ),
    )

    design = plan.work_orders[0]
    implementation = plan.work_orders[1]

    messages = bus.pending("architect", project_id="p-e2e", task_id=design.id)
    assert len(messages) == 1
    assert messages[0].type == "task_assignment"
    bus.ack(messages[0].message_id, "architect")
    work_orders.start(design.id)
    completed_design = work_orders.complete(design.id, ("artifact://design-1",))
    assert completed_design.state == "completed"

    assigned = work_orders.assign(implementation.id, "coder")
    assert assigned.state == "assigned"
    messages = bus.pending("coder", project_id="p-e2e", task_id=implementation.id)
    assert len(messages) == 1
    bus.ack(messages[0].message_id, "coder")
    work_orders.start(implementation.id)
    completed = work_orders.complete(
        implementation.id,
        ("artifact://implementation-1",),
    )
    assert completed.state == "completed"

    assert bus.status(messages[0].message_id) == "acknowledged"
    assert len(bus.pending("architect", project_id="p-e2e")) == 0
    assert len(bus.pending("coder", project_id="p-e2e")) == 0
    assert len(work_orders.list("p-e2e", state="completed")) == 2
