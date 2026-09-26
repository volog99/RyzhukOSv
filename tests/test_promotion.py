import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.model_management import ModelArtifact
from ryzhuk_os.model_registry import ModelRegistry
from ryzhuk_os.promotion import ApprovalToken, PromotionManager

NOW = "2029-01-01T00:00:00Z"
FUTURE = "2030-01-01T00:00:00Z"
PAST = "2000-01-01T00:00:00Z"


class TestPromotion(unittest.TestCase):
    def setUp(self):
        self.registry = ModelRegistry()
        self.registry.register(ModelArtifact(id="m1", hash="h1"))
        self.registry.register(ModelArtifact(id="m2", hash="h2"))
        self.registry.set_slot("stable", "m1")
        self.registry.set_slot("candidate", "m2")
        self.manager = PromotionManager(self.registry, now=NOW)

    def test_a_token_binds_to_the_exact_artifact_hash(self):
        token = ApprovalToken(id="t1", artifact_hash="h2", expires_at=FUTURE)
        self.assertTrue(token.is_valid("h2", NOW))
        self.assertFalse(token.is_valid("h1", NOW))

    def test_an_expired_token_is_rejected(self):
        token = ApprovalToken(id="t1", artifact_hash="h2", expires_at=PAST)
        with self.assertRaises(ContractValidationError):
            self.manager.promote(token, "m2")

    def test_a_token_for_a_different_artifact_is_rejected(self):
        token = ApprovalToken(id="t1", artifact_hash="h1", expires_at=FUTURE)
        with self.assertRaises(ContractValidationError):
            self.manager.promote(token, "m2")

    def test_a_valid_token_promotes_candidate_to_stable(self):
        token = ApprovalToken(id="t1", artifact_hash="h2", expires_at=FUTURE)
        slots = self.manager.promote(token, "m2")
        self.assertEqual(slots["stable"], "m2")
        self.assertEqual(slots["recovery"], "m1")

    def test_a_critical_regression_triggers_rollback(self):
        token = ApprovalToken(id="t1", artifact_hash="h2", expires_at=FUTURE)
        self.manager.promote(token, "m2")
        result = self.manager.monitor_canary({"acl": 0.9}, {"acl": 0.7})
        self.assertTrue(result["rolled_back"])
        self.assertEqual(self.registry.slot("stable").artifact_id, "m1")

    def test_no_critical_regression_keeps_the_new_stable(self):
        token = ApprovalToken(id="t1", artifact_hash="h2", expires_at=FUTURE)
        self.manager.promote(token, "m2")
        result = self.manager.monitor_canary({"italiano": 0.8}, {"italiano": 0.9})
        self.assertFalse(result["rolled_back"])
        self.assertEqual(self.registry.slot("stable").artifact_id, "m2")


if __name__ == "__main__":
    unittest.main()
