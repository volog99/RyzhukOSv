import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.model_management import ModelArtifact
from ryzhuk_os.model_registry import ModelRegistry


def _artifact(artifact_id, hash_=None, base_id=""):
    return ModelArtifact(
        id=artifact_id, hash=hash_ or ("h-" + artifact_id), base_id=base_id
    )


class TestModelRegistry(unittest.TestCase):
    def setUp(self):
        self.registry = ModelRegistry()

    def test_register_and_lookup(self):
        self.registry.register(_artifact("m1"))
        self.assertEqual(self.registry.artifact("m1").id, "m1")

    def test_registering_the_same_id_with_a_different_hash_is_refused(self):
        self.registry.register(_artifact("m1", hash_="aaa"))
        with self.assertRaises(ContractValidationError):
            self.registry.register(_artifact("m1", hash_="bbb"))

    def test_lineage_walks_from_adapter_to_base(self):
        self.registry.register(_artifact("base", hash_="b"))
        self.registry.register(_artifact("lora", hash_="l", base_id="base"))
        self.assertEqual(self.registry.lineage("lora"), ("lora", "base"))

    def test_setting_a_slot_to_an_unknown_artifact_is_refused(self):
        with self.assertRaises(ContractValidationError):
            self.registry.set_slot("stable", "manca")

    def test_the_same_artifact_cannot_occupy_two_slots(self):
        self.registry.register(_artifact("m1"))
        self.registry.set_slot("stable", "m1")
        with self.assertRaises(ContractValidationError):
            self.registry.set_slot("recovery", "m1")

    def test_promotion_moves_candidate_to_stable_and_old_stable_to_recovery(self):
        self.registry.register(_artifact("m1"))
        self.registry.register(_artifact("m2"))
        self.registry.set_slot("stable", "m1")
        self.registry.set_slot("candidate", "m2")
        slots = self.registry.promote(owner_approved=True)
        self.assertEqual(slots["stable"], "m2")
        self.assertEqual(slots["recovery"], "m1")
        self.assertEqual(slots["candidate"], "")

    def test_promotion_requires_owner_approval(self):
        self.registry.register(_artifact("m1"))
        self.registry.set_slot("candidate", "m1")
        with self.assertRaises(ContractValidationError):
            self.registry.promote(owner_approved=False)

    def test_promotion_without_a_candidate_is_refused(self):
        with self.assertRaises(ContractValidationError):
            self.registry.promote(owner_approved=True)

    def test_rollback_restores_recovery_to_stable(self):
        self.registry.register(_artifact("m1"))
        self.registry.register(_artifact("m2"))
        self.registry.set_slot("stable", "m1")
        self.registry.set_slot("candidate", "m2")
        self.registry.promote(owner_approved=True)
        self.registry.rollback()
        self.assertEqual(self.registry.slot("stable").artifact_id, "m1")

    def test_rollback_without_recovery_is_refused(self):
        with self.assertRaises(ContractValidationError):
            self.registry.rollback()


if __name__ == "__main__":
    unittest.main()
