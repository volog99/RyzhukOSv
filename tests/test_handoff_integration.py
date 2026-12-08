import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace

from pathlib import Path
from unittest.mock import patch

from ryzhuk_os.agent_execution import AgentExecutionLoop
from ryzhuk_os.agent_inbox import AgentInbox
from ryzhuk_os.agent_message_bus import AgentMessageBus, MessageBusError
from ryzhuk_os.agent_orchestrator import AgentSpec, CommunicationPacket, LeadAgent
from ryzhuk_os.context_broker import ContextBroker
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.execution_plane import ExecutionPlane
from ryzhuk_os.work_order_execution_bridge import WorkOrderExecutionBridge
from ryzhuk_os.work_orders import WorkOrderEngine


def coordinator(db):
    repo = ContractRepository(db, threading.RLock())
    bus = AgentMessageBus(repo)
    orders = WorkOrderEngine(repo, bus)
    agents = (
        AgentSpec("writer", "Writer", ("writing",)),
        AgentSpec("review", "Review", ("review",)),
        AgentSpec("approver", "Approver", ("review",)),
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


class HandoffIntegrationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)

    def test_handoff_inbox_and_ack_survive_reopening_database(self):
        db_path = self.path / "work.sqlite"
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
            with self.assertRaisesRegex(MessageBusError, "not authorized"):
                lead.bus.ack(message_id, "writer")
            inbox.acknowledge(message_id)
            inbox.reject(rejected_id, reason="Use the first draft")

        with closing(sqlite3.connect(db_path)) as db:
            lead = coordinator(db)
            assert lead.bus.status(message_id) == "acknowledged"
            assert lead.bus.status(rejected_id) == "rejected"
            assert not AgentInbox(lead.bus, "review").list().messages
            assert lead.work_orders.get(packet.work_order_id).assigned_agent == "writer"


    def test_invalid_handoff_is_not_published(self):
        cases = (
            ({"recipient": "*"}, "registered recipient"),
            ({"recipient": "writer"}, "registered recipient"),
            ({"sender": "stranger"}, "assigned agent"),
            ({"requested_action": " "}, "next action"),
            ({"artifact_refs": (" ",)}, "evidence reference"),
            ({"work_order_id": "missing"}, "work order not found"),
        )
        for changes, error in cases:
            with self.subTest(changes=changes), closing(sqlite3.connect(":memory:")) as db:
                lead = coordinator(db)
                packet = create_packet(lead)
                with self.assertRaisesRegex(ValueError, error):
                    lead.send(replace(packet, **changes))
                assert not lead.bus.pending("review")


    def test_accept_after_receipt_is_durable_and_notifies_only_once(self):
        path = self.path / "accepted.sqlite"
        with closing(sqlite3.connect(path)) as db:
            lead = coordinator(db)
            packet = create_packet(lead)
            message_id = lead.send(packet)
            original = lead.work_orders.get(packet.work_order_id)
            inbox = AgentInbox(lead.bus, "review")
            inbox.acknowledge(message_id)
            assert lead.work_orders.get(original.id) == original
            with self.assertRaisesRegex(ValueError, "not authorized"):
                lead.accept_handoff(message_id, "writer")
            seen = []
            lead.bus.subscribe(
                lambda _message: seen.append(lead.work_orders.get(original.id).assigned_agent)
            )
            accepted = lead.accept_handoff(message_id, "review")
            assert accepted.assigned_agent == "review"
            assert accepted.revision == original.revision + 1
            assert replace(accepted, assigned_agent="writer", revision=original.revision,
                           updated_at=original.updated_at) == original
            assert seen == ["review"]
            with self.assertRaisesRegex(ValueError, "expected revision"):
                lead.work_orders.start(original.id, expected=original)

        with closing(sqlite3.connect(path)) as db:
            lead = coordinator(db)
            assert lead.bus.status(message_id) == "accepted"
            assert lead.accept_handoff(message_id, "review") == accepted
            notices = lead.bus.pending("review", message_types=("task_assignment",))
            assert len(notices) == 1
            assert notices[0].causation_id == message_id
            assert notices[0].task_id == original.id

            executions = []

            class FakeAdapter:
                def execute(self, request):
                    executions.append(request.agent_id)
                    return {"completed": True}

            bridge = WorkOrderExecutionBridge(
                lead.work_orders, AgentExecutionLoop(ExecutionPlane())
            )
            cycle = bridge.execute(original.id, FakeAdapter())
            assert cycle.status == "succeeded"
            assert executions == ["review"]
            assert lead.work_orders.get(original.id).state == "completed"
            with self.assertRaisesRegex(ValueError, "expected revision"):
                bridge.execute(original.id, FakeAdapter())
            assert executions == ["review"]


    def test_transfer_rolls_back_if_notice_cannot_be_saved(self):
        path = self.path / "rollback.sqlite"
        with closing(sqlite3.connect(path)) as db:
            lead = coordinator(db)
            packet = create_packet(lead)
            message_id = lead.send(packet)

            def fail(_notice):
                raise OSError("test write failure")

            with (
                patch.object(lead.bus, "message_event", side_effect=fail),
                self.assertRaisesRegex(OSError, "test write failure"),
            ):
                lead.accept_handoff(message_id, "review")

        with closing(sqlite3.connect(path)) as db:
            lead = coordinator(db)
            assert lead.bus.status(message_id) == "pending"
            assert lead.work_orders.get(packet.work_order_id).assigned_agent == "writer"
            assert not lead.bus.pending("review", message_types=("task_assignment",))
            assert lead.accept_handoff(message_id, "review").assigned_agent == "review"


    def test_accept_refuses_rejected_proposal_or_running_order(self):
        for reason in ("rejected", "started"):
            with self.subTest(reason=reason), closing(sqlite3.connect(":memory:")) as db:
                lead = coordinator(db)
                packet = create_packet(lead)
                if reason == "started":
                    lead.work_orders.start(packet.work_order_id)
                message_id = lead.send(packet)
                if reason == "rejected":
                    AgentInbox(lead.bus, "review").reject(message_id, reason="Declined")
                with self.assertRaisesRegex(ValueError, "rejected|not started"):
                    lead.accept_handoff(message_id, "review")
                assert lead.work_orders.get(packet.work_order_id).assigned_agent == "writer"


    def test_competing_transfers_have_one_winner_across_connections(self):
        path = self.path / "race.sqlite"
        with closing(sqlite3.connect(path)) as db:
            lead = coordinator(db)
            packet = create_packet(lead)
            first = lead.send(packet)
            second = lead.send(replace(packet, recipient="approver", sender="lead"))

        barrier = threading.Barrier(2)
        def accept(candidate):
            message_id, agent_id = candidate
            with closing(sqlite3.connect(path)) as db:
                lead = coordinator(db)
                barrier.wait(timeout=5)
                try:
                    return lead.accept_handoff(message_id, agent_id).assigned_agent
                except ValueError as exc:
                    assert "revision" in str(exc)
                    return None

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(accept, [(first, "review"), (second, "approver")]))
        winners = [name for name in results if name]
        assert len(winners) == 1
        with closing(sqlite3.connect(path)) as db:
            lead = coordinator(db)
            assert lead.work_orders.get(packet.work_order_id).assigned_agent == winners[0]
            all_notices = [m for name in ("review", "approver") for m in lead.bus.pending(
                name, message_types=("task_assignment",))]
            assert len(all_notices) == 1
            assert all_notices[0].recipient == winners[0]
