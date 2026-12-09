import json
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

import jsonschema

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.handoff import Handoff, HandoffStatus
from ryzhuk_os.contracts.work_order import Office

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "contracts" / "handoff.schema.json"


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
        handoff = make_handoff(status=HandoffStatus.ACCEPTED, received_evidence=("design-spec@1",))
        self.assertEqual(decode_contract(encode_contract(handoff)), handoff)

    def test_same_office_with_another_role_is_valid(self):
        # Prima la regola era «due uffici diversi»: con la sola DIRECTION ogni
        # passaggio sarebbe fallito. Ora basta cambiare ruolo (S03).
        handoff = make_handoff(
            from_office=Office.DIRECTION,
            to_office=Office.DIRECTION,
            from_role="Project Manager",
            to_role="QA Lead",
        )
        self.assertEqual(decode_contract(encode_contract(handoff)), handoff)

    def test_same_role_and_same_agent_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "cambiare ruolo o agente"):
            make_handoff(
                from_office=Office.DIRECTION,
                to_office=Office.DIRECTION,
                to_role="Product Designer",
                from_agent="agente-1",
                to_agent="agente-1",
            )

    def test_same_role_without_agents_is_rejected(self):
        # Valori vuoti: nessun agente nominato non vale come «agente diverso».
        with self.assertRaisesRegex(ContractValidationError, "cambiare ruolo o agente"):
            make_handoff(to_office=Office.DESIGN, to_role="Product Designer")

    def test_same_role_with_one_agent_missing_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "cambiare ruolo o agente"):
            make_handoff(to_office=Office.DESIGN, to_role="Product Designer", to_agent="agente-2")

    def test_same_role_between_two_agents_is_valid(self):
        handoff = make_handoff(
            to_office=Office.DESIGN,
            to_role="Product Designer",
            from_agent="agente-1",
            to_agent="agente-2",
        )
        self.assertEqual(handoff.to_dict()["fromAgent"], "agente-1")
        self.assertEqual(handoff.to_dict()["toAgent"], "agente-2")
        self.assertEqual(decode_contract(encode_contract(handoff)), handoff)

    def test_an_old_web_to_design_row_is_still_readable(self):
        # Riga salvata prima di S03: uffici legacy, nessun campo agente.
        row = {
            "contractType": "handoff",
            "schemaVersion": "1.0",
            "data": {
                "id": "handoff-old",
                "projectId": "project-1",
                "workOrderId": "wo-1",
                "correlationId": "corr-1",
                "fromOffice": "web",
                "toOffice": "design",
                "fromRole": "Frontend/UI Engineer",
                "toRole": "Product Designer",
                "deliverable": "pagina pronta",
                "acceptance": "contrasto verificato",
                "evidence": ["page@1"],
                "status": "proposed",
            },
        }
        handoff = decode_contract(row)
        self.assertEqual(handoff.from_office, Office.WEB)
        self.assertEqual(handoff.to_office, Office.DESIGN)
        self.assertEqual(handoff.from_agent, "")
        self.assertEqual(handoff.to_agent, "")

    def test_an_old_row_with_the_same_role_across_offices_is_still_readable(self):
        # La regola vecchia accettava lo stesso ruolo fra due uffici diversi
        # («Solution Architect» sta sia in DIRECTION sia in WEB).
        handoff = make_handoff(
            from_office=Office.DIRECTION,
            to_office=Office.WEB,
            from_role="Solution Architect",
            to_role="Solution Architect",
        )
        self.assertEqual(Handoff.from_dict(handoff.to_dict()), handoff)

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


class TestHandoffSchema(unittest.TestCase):
    def setUp(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        self.validator = jsonschema.Draft202012Validator(schema)

    def test_every_shape_of_the_contract_matches_the_schema(self):
        for handoff in (
            make_handoff(),
            make_handoff(from_agent="agente-1", to_agent="agente-2"),
            make_handoff(status=HandoffStatus.ACCEPTED, received_evidence=("design-spec@1",)),
            make_handoff(status=HandoffStatus.REJECTED, note="manca il contrasto"),
        ):
            with self.subTest(status=handoff.status):
                self.validator.validate(handoff.to_dict())

    def test_the_schema_still_reads_the_legacy_offices(self):
        payload = make_handoff(from_office=Office.WEB, to_office=Office.DESIGN).to_dict()
        self.validator.validate(payload)

    def test_the_schema_reads_a_real_row_saved_before_s03(self):
        # Forma esatta di `to_dict` prima di S03: nessun campo agente.
        old_row = {
            "id": "handoff-old",
            "projectId": "project-1",
            "workOrderId": "wo-1",
            "correlationId": "corr-1",
            "fromOffice": "web",
            "toOffice": "design",
            "fromRole": "Frontend/UI Engineer",
            "toRole": "Product Designer",
            "deliverable": "pagina pronta",
            "acceptance": "contrasto verificato",
            "evidence": ["page@1"],
            "receivedEvidence": [],
            "status": "proposed",
            "note": "",
            "revision": 0,
            "createdAt": "2026-11-01T10:00:00Z",
            "updatedAt": "2026-11-01T10:00:00Z",
            "schemaVersion": "1.0",
        }
        self.validator.validate(old_row)
        self.assertEqual(Handoff.from_dict(old_row).to_agent, "")

    def test_the_schema_rejects_an_unknown_office(self):
        payload = make_handoff().to_dict()
        payload["toOffice"] = "marketing"
        with self.assertRaises(jsonschema.ValidationError):
            self.validator.validate(payload)

    def test_the_schema_rejects_a_handoff_without_evidence(self):
        payload = make_handoff().to_dict()
        payload["evidence"] = []
        with self.assertRaises(jsonschema.ValidationError):
            self.validator.validate(payload)
