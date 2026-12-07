import sqlite3
import threading
from contextlib import closing
from dataclasses import replace

import pytest

from ryzhuk_os.agent_inbox import AgentInbox
from ryzhuk_os.agent_message_bus import AgentMessageBus, MessageBusError
from ryzhuk_os.agent_orchestrator import AgentSpec, CommunicationPacket, LeadAgent
from ryzhuk_os.context_broker import ContextBroker
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.work_orders import WorkOrderEngine


def coordinator(db):
    repo = ContractRepository(db, threading.RLock())
    bus = AgentMessageBus(repo)
    orders = WorkOrderEngine(repo, bus)
    agents = (
        AgentSpec("writer", "Writer", ("writing",)),
        AgentSpec("review", "Review", ("review",)),
    )
    return LeadAgent(work_orders=orders, bus=bus, context=ContextBroker(repo, bus), agents=agents)


def create_packet(lead):
    order = lead.work_orders.create(
        project_id="p", title="Draft", objective="Prepare the guide", assigned_agent="writer"
    )
    return CommunicationPacket(
        sender="writer",
        recipient="review",
        work_order_id=order.id,
        summary="Draft complete",
        artifact_refs=("artifact://draft",),
        requested_action="Review the draft",
        open_questions=("Check the example",),
    )


def test_handoff_inbox_and_ack_survive_reopening_database(tmp_path):
    db_path = tmp_path / "work.sqlite"
    with closing(sqlite3.connect(db_path)) as db:
        lead = coordinator(db)
        packet = create_packet(lead)
        message_id = lead.send(packet)
        rejected_id = lead.send(replace(packet, summary="Alternative draft"))

    with closing(sqlite3.connect(db_path)) as db:
        lead = coordinator(db)
        inbox = AgentInbox(lead.bus, "review")
        message = inbox.get(message_id)
        assert message.project_id == "p"
        assert message.task_id == packet.work_order_id
        assert message.objective == "Prepare the guide"
        assert message.summary == packet.summary
        assert message.requested_action == packet.requested_action
        assert message.artifact_refs == packet.artifact_refs
        assert message.open_questions == packet.open_questions
        with pytest.raises(MessageBusError, match="not authorized"):
            lead.bus.ack(message_id, "writer")
        inbox.acknowledge(message_id)
        inbox.reject(rejected_id, reason="Use the first draft")

    with closing(sqlite3.connect(db_path)) as db:
        lead = coordinator(db)
        assert lead.bus.status(message_id) == "acknowledged"
        assert lead.bus.status(rejected_id) == "rejected"
        assert not AgentInbox(lead.bus, "review").list().messages
        assert lead.work_orders.get(packet.work_order_id).assigned_agent == "writer"


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"recipient": "*"}, "registered recipient"),
        ({"recipient": "writer"}, "registered recipient"),
        ({"sender": "stranger"}, "assigned agent"),
        ({"requested_action": " "}, "next action"),
        ({"artifact_refs": (" ",)}, "evidence reference"),
        ({"work_order_id": "missing"}, "work order not found"),
    ],
)
def test_invalid_handoff_is_not_published(changes, error):
    with closing(sqlite3.connect(":memory:")) as db:
        lead = coordinator(db)
        packet = create_packet(lead)
        with pytest.raises(ValueError, match=error):
            lead.send(replace(packet, **changes))
        assert not lead.bus.pending("review")
