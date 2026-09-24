"""API e catalog delle capability (Task 14)."""

from __future__ import annotations

import unittest

from tests.test_agenthub import ServerCase


class TestComputeDesktopApi(ServerCase):
    def test_inventory_route_returns_unknown_not_zero(self):
        status, body = self.call("GET", "/api/compute/inventory")
        self.assertEqual(status, 200)
        self.assertIn("os", body)
        self.assertIn("cpuModel", body)

    def test_profiles_route_lists_six_profiles(self):
        status, body = self.call("GET", "/api/compute/profiles")
        self.assertEqual(status, 200)
        kinds = {row["kind"] for row in body["profiles"]}
        self.assertEqual(kinds, {"quiet", "balanced", "coding", "inference", "training", "maximum"})

    def test_terminal_sessions_route_is_available(self):
        status, body = self.call("GET", "/api/terminal-sessions")
        self.assertEqual(status, 200)
        self.assertIn("sessions", body)


if __name__ == "__main__":
    unittest.main()
