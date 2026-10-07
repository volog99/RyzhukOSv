import unittest

from ryzhuk_os.cognitive_service import CognitiveService
from tests.test_ryzhuk_os import ServerCase


class TestCognitiveService(unittest.TestCase):
    def test_state_exposes_modes_layout_health_and_inbox(self):
        service = CognitiveService()
        state = service.state()
        self.assertEqual(set(state), {"modes", "layout", "health", "inbox"})
        self.assertIn("focus", state["modes"])

    def test_run_command_routes_through_the_broker(self):
        service = CognitiveService()
        result = service.run_command("vai squadra")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["action"], "navigate")

    def test_set_layout_normalizes_a_corrupted_mode(self):
        service = CognitiveService()
        layout = service.set_layout({"mode": "fantasma"})
        self.assertEqual(layout["mode"], "focus")


class TestCognitiveHttp(ServerCase):
    def test_the_cognitive_state_route_answers(self):
        status, body = self.call("GET", "/api/cognitive/state")
        self.assertEqual(status, 200)
        self.assertIn("modes", body)
        self.assertIn("health", body)

    def test_the_command_route(self):
        status, body = self.call(
            "POST", "/api/cognitive/command", {"text": "vai squadra"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["action"], "navigate")


if __name__ == "__main__":
    unittest.main()
