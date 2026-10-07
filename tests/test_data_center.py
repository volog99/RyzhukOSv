import unittest

from ryzhuk_os.data_center import DataCenter
from tests.test_ryzhuk_os import ServerCase


class TestDataCenter(unittest.TestCase):
    def test_state_exposes_vault_lineage_and_feedback(self):
        center = DataCenter()
        state = center.state()
        for key in (
            "vaultSize",
            "vaultIntegrity",
            "lineageNodes",
            "feedbackCount",
            "revokedCount",
        ):
            self.assertIn(key, state)
        self.assertTrue(state["vaultIntegrity"])

    def test_capture_is_idempotent_and_integrity_holds(self):
        center = DataCenter()
        center.capture({"event_id": "e1", "text": "primo"})
        center.capture({"event_id": "e1", "text": "primo"})
        self.assertEqual(center.state()["vaultSize"], 1)
        self.assertTrue(center.state()["vaultIntegrity"])

    def test_link_builds_lineage(self):
        center = DataCenter()
        center.link("modello", "adapter", "derived_from")
        self.assertGreater(center.state()["lineageNodes"], 0)


class TestDataCenterHttp(ServerCase):
    def test_the_data_state_route_answers(self):
        status, body = self.call("GET", "/api/data/state")
        self.assertEqual(status, 200)
        self.assertIn("vaultSize", body)
        self.assertIn("vaultIntegrity", body)

    def test_the_capture_route(self):
        status, body = self.call(
            "POST", "/api/data/capture", {"event_id": "e1", "text": "x"}
        )
        self.assertEqual(status, 200)
        self.assertTrue(body["integrity"])


if __name__ == "__main__":
    unittest.main()
