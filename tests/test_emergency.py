import unittest

from ryzhuk_os.emergency import EmergencyController, ReplayCursor


class _Broker:
    def __init__(self, denied=()):
        self.denied = set(denied)
        self.calls = []

    def check(self, action):
        self.calls.append(action)
        if action in self.denied:
            raise PermissionError("negato")


class TestReplayCursor(unittest.TestCase):
    def setUp(self):
        self.events = [
            {"id": "e0", "kind": "inizio"},
            {"id": "e1", "kind": "azione", "anomaly": True},
            {"id": "e2", "kind": "fine"},
        ]

    def test_cursor_walks_forward_and_backward(self):
        cursor = ReplayCursor(self.events)
        self.assertEqual(cursor.next()["id"], "e0")
        self.assertEqual(cursor.next()["id"], "e1")
        self.assertEqual(cursor.prev()["id"], "e0")

    def test_jump_to_anomaly(self):
        cursor = ReplayCursor(self.events)
        self.assertEqual(cursor.jump_to_anomaly()["id"], "e1")
        self.assertEqual(cursor.position(), 1)

    def test_jump_out_of_range_returns_none(self):
        cursor = ReplayCursor(self.events)
        self.assertIsNone(cursor.jump_to(99))


class TestEmergencyController(unittest.TestCase):
    def test_freeze_goes_through_the_broker(self):
        broker = _Broker()
        controller = EmergencyController(broker)
        controller.freeze_agent()
        self.assertIn("freeze_agent", broker.calls)
        self.assertTrue(controller.state["frozen"])

    def test_a_denied_emergency_action_raises(self):
        controller = EmergencyController(_Broker(denied={"revoke_network"}))
        with self.assertRaises(PermissionError):
            controller.revoke_network()

    def test_terminate_gpu_requires_a_lease_capability(self):
        controller = EmergencyController(_Broker())
        with self.assertRaises(PermissionError):
            controller.terminate_gpu(lease_allows_terminate=False)
        controller.terminate_gpu(lease_allows_terminate=True)
        self.assertTrue(controller.state["gpu_terminated"])


if __name__ == "__main__":
    unittest.main()
