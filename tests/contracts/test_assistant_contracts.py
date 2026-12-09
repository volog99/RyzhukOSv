import json
import unittest
from pathlib import Path

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.tools import ToolManifestRecord
from ryzhuk_os.contracts.work_order import WorkOrder

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "schemas"


def _load(name: str) -> dict:
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))


class TestAssistantSchemas(unittest.TestCase):
    """Le JSON Schema sono artefatti validi e coerenti con i contratti."""

    def test_action_plan_schema_is_a_valid_json_schema(self):
        schema = _load("action_plan.schema.json")
        self.assertEqual(schema.get("type"), "object")
        self.assertTrue(schema.get("required"))
        self.assertTrue(schema.get("properties"))

    def test_tool_call_schema_is_a_valid_json_schema(self):
        schema = _load("tool_call.schema.json")
        self.assertEqual(schema.get("type"), "object")
        self.assertTrue(schema.get("required"))
        self.assertTrue(schema.get("properties"))

    def test_action_plan_schema_requires_the_work_order_core(self):
        required = set(_load("action_plan.schema.json")["required"])
        for field in (
            "id",
            "objective",
            "owningOffice",
            "responsibleRole",
            "riskLevel",
        ):
            self.assertIn(field, required)

    def test_action_plan_reads_old_offices_and_writes_direction(self):
        # S03: i valori vecchi restano leggibili, quelli nuovi sono `direction`.
        properties = _load("action_plan.schema.json")["properties"]
        for field in ("owningOffice", "requestingOffice"):
            with self.subTest(field=field):
                self.assertEqual(
                    set(properties[field]["enum"]),
                    {"direction", "web", "design", "strategy", "content"},
                )
                self.assertEqual(properties[field]["default"], "direction")

    def test_tool_call_schema_requires_the_tool_core(self):
        required = set(_load("tool_call.schema.json")["required"])
        for field in ("name", "inputs", "outputs"):
            self.assertIn(field, required)


class TestAssistantContractValidation(unittest.TestCase):
    """I contratti Python applicano gli stessi vincoli delle schema."""

    def test_a_valid_action_plan_is_accepted(self):
        order = WorkOrder.from_dict(
            {
                "id": "wo-1",
                "projectId": "p",
                "requestingOffice": "direction",
                "owningOffice": "web",
                "responsibleRole": "Frontend/UI Engineer",
                "objective": "Pubblica la pagina",
                "acceptanceCriteria": ["test verdi"],
                "requiredEvidence": ["diff"],
                "riskLevel": "low",
                "dataClassification": "internal",
            }
        )
        self.assertEqual(order.objective, "Pubblica la pagina")

    def test_a_missing_field_action_plan_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            WorkOrder.from_dict(
                {
                    "id": "wo-1",
                    "projectId": "p",
                    "requestingOffice": "direction",
                    "owningOffice": "web",
                    "responsibleRole": "Frontend/UI Engineer",
                    "objective": "",
                    "acceptanceCriteria": ["test verdi"],
                    "requiredEvidence": ["diff"],
                    "riskLevel": "low",
                    "dataClassification": "internal",
                }
            )

    def test_a_tool_without_inputs_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            ToolManifestRecord(
                name="x",
                version="1",
                author="a",
                signature="s",
                inputs=(),
                outputs=("o",),
            )

    def test_an_unauthorized_tool_class_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            ToolManifestRecord(
                name="x",
                version="1",
                author="a",
                signature="s",
                inputs=("i",),
                outputs=("o",),
                tool_class="sconosciuta",
            )


if __name__ == "__main__":
    unittest.main()
