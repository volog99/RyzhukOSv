import unittest

from ryzhuk_os.contracts.model_management import ModelArtifact
from ryzhuk_os.model_control_plane import Denied, ModelControlPlane
from ryzhuk_os.model_registry import ModelRegistry


class _Allow:
    def __init__(self, denied=()):
        self.denied = set(denied)
        self.calls = []

    def check(self, operation):
        self.calls.append(operation)
        if operation in self.denied:
            raise Denied("negato: " + operation)


class TestModelControlPlane(unittest.TestCase):
    def setUp(self):
        self.registry = ModelRegistry()
        self.broker = _Allow()
        self.plane = ModelControlPlane(self.registry, self.broker, owner=lambda: True)

    def test_inspect_goes_through_the_broker(self):
        self.plane.inspect_model()
        self.assertIn("inspect_model", self.broker.calls)

    def test_create_candidate_registers_and_sets_the_slot(self):
        artifact = ModelArtifact(id="c1", hash="h1", kind="lora")
        self.plane.create_candidate(artifact)
        self.assertEqual(self.registry.slot("candidate").artifact_id, "c1")

    def test_a_denied_operation_is_blocked_and_not_audited_as_ok(self):
        denied = ModelControlPlane(
            self.registry, _Allow(denied={"create_candidate"}), owner=lambda: True
        )
        with self.assertRaises(Denied):
            denied.create_candidate(ModelArtifact(id="c1", hash="h1"))
        self.assertEqual(denied.audit, [])

    def test_promotion_requires_the_owner(self):
        non_owner = ModelControlPlane(self.registry, self.broker, owner=lambda: False)
        with self.assertRaises(Denied):
            non_owner.promote_candidate()

    def test_rollback_requires_the_owner(self):
        non_owner = ModelControlPlane(self.registry, self.broker, owner=lambda: False)
        with self.assertRaises(Denied):
            non_owner.rollback_model()

    def test_promotion_is_recorded_in_the_audit(self):
        self.registry.register(ModelArtifact(id="m1", hash="h1"))
        self.registry.register(ModelArtifact(id="m2", hash="h2"))
        self.registry.set_slot("stable", "m1")
        self.registry.set_slot("candidate", "m2")
        self.plane.promote_candidate()
        self.assertIn({"operation": "promote_candidate", "ok": True}, self.plane.audit)

    def test_archive_experiment_is_idempotent(self):
        self.plane.archive_experiment("e1")
        self.plane.archive_experiment("e1")
        self.assertTrue(self.plane.is_archived("e1"))


if __name__ == "__main__":
    unittest.main()
