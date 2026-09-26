import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.model_management import ModelManagementService
from tests.test_ryzhuk_os import ServerCase


class TestModelManagementService(unittest.TestCase):
    def setUp(self):
        self.service = ModelManagementService()

    def test_state_exposes_slots_artifacts_jobs_and_datasets(self):
        state = self.service.state()
        self.assertEqual(set(state), {"slots", "artifacts", "jobs", "datasets"})

    def test_create_candidate_puts_the_artifact_in_the_candidate_slot(self):
        self.service.create_candidate("lora-1", "h1")
        self.assertEqual(self.service.state()["slots"]["candidate"], "lora-1")

    def test_promote_moves_candidate_to_stable(self):
        self.service.create_candidate("m1", "h1")
        self.service.create_candidate("m2", "h2")
        slots = self.service.promote("h2")
        self.assertEqual(slots["stable"], "m2")

    def test_promote_with_the_wrong_hash_is_rejected(self):
        self.service.create_candidate("m1", "h1")
        with self.assertRaises(ContractValidationError):
            self.service.promote("hash-sbagliato")

    def test_submit_training_completes_a_job(self):
        self.service.create_candidate("base", "hb")
        metrics = self.service.submit_training("j1", "lora", "base")
        self.assertIn("loss", metrics)


class TestModelManagementHttp(ServerCase):
    def test_the_state_route_answers(self):
        status, body = self.call("GET", "/api/model/state")
        self.assertEqual(status, 200)
        self.assertIn("slots", body)

    def test_candidate_and_promote_routes(self):
        self.server_module._ensure_admin()
        status, _ = self.call(
            "POST", "/api/model/candidate", {"id": "mc1", "hash": "hc1", "kind": "lora"}
        )
        self.assertEqual(status, 200)
        status, _ = self.call(
            "POST", "/api/model/candidate", {"id": "mc2", "hash": "hc2", "kind": "lora"}
        )
        self.assertEqual(status, 200)
        status, body = self.call("POST", "/api/model/promote", {"hash": "hc2"})
        self.assertEqual(status, 200)
        self.assertEqual(body["slots"]["stable"], "mc2")


if __name__ == "__main__":
    unittest.main()
