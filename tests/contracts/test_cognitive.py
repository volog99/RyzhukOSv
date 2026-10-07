import unittest

from ryzhuk_os.contracts.codec import (
    UnsupportedSchemaVersion,
    decode_contract,
    encode_contract,
)
from ryzhuk_os.contracts.cognitive import (
    DecisionRecord,
    EvidenceReference,
    Verification,
    reasoning_label,
)
from ryzhuk_os.contracts.common import ContractValidationError


class TestCognitiveContracts(unittest.TestCase):
    def test_evidence_reference_round_trips(self):
        evidence = EvidenceReference(
            id="e1", kind="test", ref="tests/test_x.py", label="verified"
        )
        self.assertEqual(decode_contract(encode_contract(evidence)), evidence)

    def test_an_unknown_truth_label_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            EvidenceReference(id="e1", kind="test", ref="r", label="magico")

    def test_a_verification_round_trips(self):
        verification = Verification(
            id="v1", verifier="critic", verdict="ok", evidence_refs=("e1",)
        )
        self.assertEqual(decode_contract(encode_contract(verification)), verification)

    def test_an_unknown_verifier_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            Verification(id="v1", verifier="oracolo", verdict="ok")

    def test_a_decision_record_round_trips(self):
        decision = DecisionRecord(
            id="d1",
            objective="correggere il bug",
            choice="patch il parser",
            alternatives=("riscrivere il modulo",),
            reasoning_exposed=True,
        )
        restored = decode_contract(encode_contract(decision))
        self.assertEqual(restored, decision)
        self.assertEqual(restored.truth_label(), "declared")

    def test_a_decision_without_reasoning_is_unavailable(self):
        decision = DecisionRecord(id="d1", objective="o", choice="c")
        self.assertEqual(decision.truth_label(), "unavailable")

    def test_a_decision_record_requires_objective_and_choice(self):
        with self.assertRaises(ContractValidationError):
            DecisionRecord(id="d1", objective="", choice="c")
        with self.assertRaises(ContractValidationError):
            DecisionRecord(id="d1", objective="o", choice="")

    def test_confidence_is_bounded(self):
        with self.assertRaises(ContractValidationError):
            DecisionRecord(id="d1", objective="o", choice="c", confidence=2.0)

    def test_truncated_reasoning_is_still_declared_not_verified(self):
        decision = DecisionRecord(
            id="d1",
            objective="o",
            choice="c",
            reasoning_exposed=True,
            reasoning_truncated=True,
        )
        self.assertEqual(decision.truth_label(), "declared")

    def test_reasoning_label(self):
        self.assertEqual(reasoning_label(True), "declared")
        self.assertEqual(reasoning_label(False), "unavailable")

    def test_an_incompatible_schema_version_is_rejected(self):
        payload = encode_contract(DecisionRecord(id="d1", objective="o", choice="c"))
        payload["schemaVersion"] = "9.9"
        with self.assertRaises(UnsupportedSchemaVersion):
            decode_contract(payload)


if __name__ == "__main__":
    unittest.main()
