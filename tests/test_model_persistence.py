import sqlite3
import threading
import unittest

from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.contracts.model_management import ModelArtifact
from ryzhuk_os.experience import ExperienceRecord, ExperienceStore
from ryzhuk_os.model_management import ModelManagementService
from ryzhuk_os.model_registry import ModelRegistry


class TestModelPersistence(unittest.TestCase):
    def setUp(self):
        self._connections = []

    def tearDown(self):
        for conn in self._connections:
            try:
                conn.close()
            except Exception:
                pass
        self._connections = []

    def _repository(self):
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.row_factory = sqlite3.Row
        self._connections.append(db)
        return ContractRepository(db, threading.RLock())

    def test_registry_round_trips_through_the_repository(self):
        repo = self._repository()
        registry = ModelRegistry()
        registry.register(ModelArtifact(id="m1", hash="h1"))
        registry.register(ModelArtifact(id="m2", hash="h2", base_id="m1"))
        registry.set_slot("stable", "m1")
        registry.set_slot("candidate", "m2")
        registry.save_to(repo)

        restored = ModelRegistry.load_from(repo)
        self.assertEqual(restored.slots(), registry.slots())
        self.assertEqual(restored.lineage("m2"), ("m2", "m1"))

    def test_experience_round_trips_through_the_repository(self):
        repo = self._repository()
        store = ExperienceStore()
        record = ExperienceRecord(id="e1", category="conversazione", text="ok")
        store.capture(record)
        store.normalize("e1")
        store.verify("e1")
        store.mark_training_eligible("e1")
        store.save_to(repo)

        restored = ExperienceStore.load_from(repo)
        self.assertEqual(restored.records()[0].state, "training_eligible")
        self.assertEqual(len(restored.eligible_records()), 1)

    def test_the_service_persists_across_restarts(self):
        repo = self._repository()
        service = ModelManagementService(repository=repo)
        service.create_candidate("m1", "h1")
        service.create_candidate("m2", "h2")
        service.promote("h2")

        restarted = ModelManagementService(repository=repo)
        self.assertEqual(restarted.state()["slots"]["stable"], "m2")
        self.assertEqual(restarted.state()["slots"]["candidate"], "")
        self.assertIn("m1", restarted.state()["artifacts"])
        self.assertIn("m2", restarted.state()["artifacts"])


if __name__ == "__main__":
    unittest.main()
