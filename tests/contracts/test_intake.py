import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.work_order import RiskLevel, WorkOrderStatus
from ryzhuk_os.intake import intake_from_request


class TestIntake(unittest.TestCase):
    def test_minimal_request_becomes_a_draft_work_order(self):
        intake = intake_from_request(
            {
                "objective": "Costruire una landing page",
                "boss": {"id": "boss-1", "name": "Capo", "role": "dirige"},
            }
        )
        self.assertEqual(intake.work_order.objective, "Costruire una landing page")
        self.assertEqual(intake.work_order.status, WorkOrderStatus.DRAFT)
        self.assertEqual(intake.work_order.risk_level, RiskLevel.LOW)
        self.assertIn("Costruire una landing page", intake.brief)

    def test_constraints_and_criteria_are_preserved(self):
        intake = intake_from_request(
            {
                "objective": "Refactor",
                "constraints": ("offline",),
                "acceptanceCriteria": ("tests pass",),
                "requiredEvidence": ("test-result",),
            }
        )
        self.assertEqual(intake.work_order.constraints, ("offline",))
        self.assertEqual(intake.work_order.acceptance_criteria, ("tests pass",))

    def test_empty_objective_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "objective"):
            intake_from_request({"objective": " "})

    def test_no_credential_leaks_into_the_intake(self):
        intake = intake_from_request(
            {
                "objective": "Deploy",
                "boss": {"id": "boss-1", "name": "Capo", "credential": "sk-secret"},
            }
        )
        self.assertNotIn("sk-secret", str(intake.requirements))
        self.assertNotIn("sk-secret", intake.brief)
