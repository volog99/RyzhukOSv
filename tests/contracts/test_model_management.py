import unittest

from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.model_management import (
    CapabilityProfile,
    DatasetManifest,
    ModelArtifact,
    ModelSlot,
    ModelTransitionEvent,
    RemoteComputeLease,
    distinct_slots,
)


class TestModelManagementContracts(unittest.TestCase):
    def test_artifact_round_trips_through_the_codec(self):
        artifact = ModelArtifact(id="m1", hash="abc123", kind="lora", base_id="base1")
        self.assertEqual(decode_contract(encode_contract(artifact)), artifact)

    def test_an_artifact_without_hash_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            ModelArtifact(id="m1", hash="")

    def test_an_unknown_artifact_kind_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            ModelArtifact(id="m1", hash="h", kind="sconosciuto")

    def test_an_unknown_slot_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            ModelSlot(id="sconosciuto", artifact_id="m1")

    def test_a_lease_round_trips(self):
        lease = RemoteComputeLease(
            id="l1", provider="runpod", instance="i1", expires_at="2026-12-31T00:00:00Z"
        )
        self.assertEqual(decode_contract(encode_contract(lease)), lease)

    def test_a_lease_requires_instance_and_expiry(self):
        with self.assertRaises(ContractValidationError):
            RemoteComputeLease(id="l1", provider="runpod", instance="", expires_at="")

    def test_a_transition_event_round_trips(self):
        event = ModelTransitionEvent(
            id="t1",
            from_artifact_id="a",
            to_artifact_id="b",
            continuity_brief="tutto ok",
        )
        self.assertEqual(decode_contract(encode_contract(event)), event)

    def test_a_dataset_manifest_round_trips(self):
        manifest = DatasetManifest(id="d1", splits={"train": 10, "test": 2})
        self.assertEqual(decode_contract(encode_contract(manifest)), manifest)

    def test_capability_confidence_is_bounded(self):
        with self.assertRaises(ContractValidationError):
            CapabilityProfile(artifact_id="m1", confidence=2.0)

    def test_the_same_artifact_cannot_occupy_two_slots(self):
        self.assertFalse(distinct_slots("m1", "m1"))
        self.assertTrue(distinct_slots("m1", "m2"))


if __name__ == "__main__":
    unittest.main()
