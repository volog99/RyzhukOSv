import unittest

from ryzhuk_os.event_buffer import EventBuffer, validate_event


class TestEventBuffer(unittest.TestCase):
    def test_a_valid_event_is_accepted(self):
        buffer = EventBuffer(capacity=2)
        result = buffer.publish({"event_id": "e1", "kind": "tool_call"})
        self.assertTrue(result["accepted"])

    def test_an_invalid_event_is_dead_lettered(self):
        buffer = EventBuffer(capacity=2)
        result = buffer.publish({"event_id": "e1"})  # nessun kind/text/type
        self.assertTrue(result["dead_lettered"])
        self.assertEqual(len(buffer.dead_letters()), 1)

    def test_backpressure_when_full(self):
        buffer = EventBuffer(capacity=1)
        buffer.publish({"event_id": "e1", "kind": "tool_call"})
        result = buffer.publish({"event_id": "e2", "kind": "tool_call"})
        self.assertTrue(result["backpressure"])
        self.assertEqual(buffer.queued(), 1)

    def test_a_retried_event_is_idempotent(self):
        buffer = EventBuffer(capacity=2)
        buffer.publish({"event_id": "e1", "kind": "tool_call"})
        result = buffer.publish({"event_id": "e1", "kind": "tool_call"})
        self.assertTrue(result["duplicate"])
        self.assertEqual(buffer.queued(), 1)

    def test_capacity_must_be_positive(self):
        with self.assertRaises(ValueError):
            EventBuffer(capacity=0)


class TestValidate(unittest.TestCase):
    def test_validate_requires_id_and_content(self):
        self.assertTrue(validate_event({"event_id": "e", "text": "x"}))
        self.assertFalse(validate_event({"event_id": "e"}))
        self.assertFalse(validate_event({"text": "x"}))


if __name__ == "__main__":
    unittest.main()
