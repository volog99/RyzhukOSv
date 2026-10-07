from __future__ import annotations

import unittest

from ryzhuk_os.agent_message_bus import (
    AgentMessage,
    AgentMessageBus,
    MessageBusError,
)


class FakeRepository:
    def __init__(self) -> None:
        self._events = []

    def append_event(self, event) -> None:
        self._events.append(event)

    def events(self, correlation_id: str = ""):
        if correlation_id:
            return [e for e in self._events if e.correlation_id == correlation_id]
        return list(self._events)


def message(**changes):
    data = {
        "type": "task_assignment",
        "sender": "director",
        "recipient": "backend",
        "summary": "Implementa il login.",
        "project_id": "ryzhuk-os",
        "task_id": "AUTH-1",
    }
    data.update(changes)
    return AgentMessage(**data)


class AgentMessageBusTests(unittest.TestCase):
    def setUp(self):
        self.repository = FakeRepository()
        self.bus = AgentMessageBus(self.repository)

    def test_publish_is_durable_and_pending(self):
        msg = message()
        self.assertEqual(self.bus.publish(msg), msg.message_id)
        pending = self.bus.pending("backend")
        self.assertEqual([item.message_id for item in pending], [msg.message_id])
        self.assertEqual(self.bus.status(msg.message_id), "pending")

    def test_pending_is_scoped_to_recipient_project_and_task(self):
        self.bus.publish(message(recipient="security", task_id="SEC-1"))
        self.bus.publish(message(task_id="AUTH-2"))
        self.bus.publish(message(project_id="other"))
        self.assertEqual(
            len(self.bus.pending("backend", project_id="ryzhuk-os", task_id="AUTH-1")),
            0,
        )
        self.assertEqual(
            len(self.bus.pending("backend", project_id="ryzhuk-os", task_id="AUTH-2")),
            1,
        )

    def test_ack_removes_message_from_pending(self):
        msg = message()
        self.bus.publish(msg)
        self.bus.ack(msg.message_id, "backend", note="ricevuto")
        self.assertEqual(self.bus.pending("backend"), [])
        self.assertEqual(self.bus.status(msg.message_id), "acknowledged")

    def test_ack_must_come_from_the_real_recipient(self):
        msg = message()
        self.bus.publish(msg)
        with self.assertRaises(MessageBusError):
            self.bus.ack(msg.message_id, "security")
        self.assertEqual(self.bus.status(msg.message_id), "pending")

    def test_reject_is_terminal_and_requires_reason(self):
        msg = message()
        self.bus.publish(msg)
        with self.assertRaises(MessageBusError):
            self.bus.reject(msg.message_id, "backend", reason="")
        self.bus.reject(msg.message_id, "backend", reason="scope non autorizzato")
        self.assertEqual(self.bus.status(msg.message_id), "rejected")
        with self.assertRaises(MessageBusError):
            self.bus.ack(msg.message_id, "backend")

    def test_invalid_message_is_rejected_before_publishing(self):
        with self.assertRaises(MessageBusError):
            message(type="unknown")
        with self.assertRaises(MessageBusError):
            message(project_id="", task_id="")

    def test_subscriber_is_best_effort(self):
        received = []
        self.bus.subscribe(received.append)
        self.bus.subscribe(lambda _message: 1 / 0)
        msg = message()
        self.bus.publish(msg)
        self.assertEqual([item.message_id for item in received], [msg.message_id])


if __name__ == "__main__":
    unittest.main()
