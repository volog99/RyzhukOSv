import unittest
from dataclasses import FrozenInstanceError

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.handoff import Handoff, HandoffStatus
from ryzhuk_os.contracts.work_order import Office


def make_handoff(**overrides):
    base = {
        "id": "handoff-1",
        "project_id": "project-1",
        "work_order_id": "wo-1",
        "correlation_id": "corr-1",
        "from_office": Office.DESIGN,
        "to_office": Office.WEB,
        "from_role": "Product Designer",
        "to_role": "Frontend/UI Engineer",
        "deliverable": "specifiche di interfaccia",
        "acceptance": "ogni stato documentato",
        "evidence": ("design-spec@1",),
    }
    base.update(overrides)
    return Handoff(**base)


class TestHandoffContract(unittest.TestCase):
    def test_round_trip_keeps_offices_correlation_and_evidence(self):
        handoff = make_handoff()
        self.assertEqual(decode_contract(encode_contract(handoff)), handoff)
        self.assertEqual(handoff.schema_version, "1.0")
        self.assertEqual(handoff.status, HandoffStatus.PROPOSED)

    def test_accepted_round_trip_keeps_received_evidence(self):
        handoff = make_handoff(
            status=HandoffStatus.ACCEPTED, received_evidence=("design-spec@1",)
        )
        self.assertEqual(decode_contract(encode_contract(handoff)), handoff)

    def test_a_handoff_must_cross_two_offices(self):
        with self.assertRaisesRegex(ContractValidationError, "different offices"):
            make_handoff(to_office=Office.DESIGN)

    def test_a_handoff_without_evidence_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "evidence"):
            make_handoff(evidence=())

    def test_an_accepted_handoff_needs_the_received_evidence(self):
        with self.assertRaisesRegex(ContractValidationError, "received evidence"):
            make_handoff(status=HandoffStatus.ACCEPTED)

    def test_a_rejected_handoff_needs_a_reason(self):
        with self.assertRaisesRegex(ContractValidationError, "reason"):
            make_handoff(status=HandoffStatus.REJECTED)

    def test_required_text_fields_are_checked(self):
        for field in (
            "id",
            "project_id",
            "work_order_id",
            "correlation_id",
            "from_role",
            "to_role",
            "deliverable",
            "acceptance",
        ):
            with self.subTest(field=field):
                with self.assertRaises(ContractValidationError):
                    make_handoff(**{field: " "})

    def test_the_contract_is_immutable(self):
        handoff = make_handoff()
        with self.assertRaises(FrozenInstanceError):
            handoff.status = HandoffStatus.COMPLETED
