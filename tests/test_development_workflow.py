import unittest
from decimal import Decimal

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.development import EvidenceRef, StructuredFailure
from ryzhuk_os.contracts.work_order import (
    Budget,
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
    WorkOrderStatus,
)
from ryzhuk_os.development_workflow import DevelopmentWorkflow


def order() -> WorkOrder:
    return WorkOrder(
        id="wo-1",
        project_id="project-1",
        requesting_office=Office.DIRECTION,
        owning_office=Office.WEB,
        responsible_role="Backend & Systems Engineer",
        objective="Add a test",
        acceptance_criteria=("test exists",),
        required_evidence=("test-log",),
        risk_level=RiskLevel.LOW,
        data_classification=DataClassification.INTERNAL,
        budget=Budget(max_usd=Decimal("0")),
    )


def evidence() -> EvidenceRef:
    return EvidenceRef("ev-1", "wo-1", "run-1", "test-log", "artifact://test", "a" * 64)


class TestDevelopmentWorkflow(unittest.TestCase):
    def test_submit_and_transition_to_approval(self):
        workflow = DevelopmentWorkflow()
        accepted = workflow.submit(order())
        self.assertEqual(accepted.status, "accepted")
        workflow.transition("wo-1", "start")
        workflow.transition("wo-1", "verify")
        approval_id = workflow.request_owner_approval("wo-1", "commit.prepare")
        waiting = workflow.get("wo-1")
        self.assertEqual(waiting.status, "awaiting_approval")
        self.assertEqual(waiting.approval_request_id, approval_id)

    def test_success_requires_verification_evidence(self):
        workflow = DevelopmentWorkflow()
        workflow.submit(order())
        workflow.transition("wo-1", "start")
        workflow.transition("wo-1", "verify")
        workflow.request_owner_approval("wo-1", "commit.prepare")
        with self.assertRaisesRegex(ContractValidationError, "evidence"):
            workflow.transition("wo-1", "approve")
        workflow.add_evidence("wo-1", evidence())
        self.assertEqual(workflow.transition("wo-1", "approve").status, "succeeded")

    def test_invalid_transition_and_duplicate_event_are_rejected(self):
        workflow = DevelopmentWorkflow()
        workflow.submit(order())
        with self.assertRaisesRegex(ContractValidationError, "transition"):
            workflow.transition("wo-1", "approve")
        workflow.transition("wo-1", "start")
        with self.assertRaisesRegex(ContractValidationError, "transition"):
            workflow.transition("wo-1", "start")

    def test_failure_and_cancellation_are_structured(self):
        workflow = DevelopmentWorkflow()
        workflow.submit(order())
        workflow.transition("wo-1", "start")
        failure = StructuredFailure("MODEL_OFFLINE", "model", "offline", True, False)
        failed = workflow.fail("wo-1", failure)
        self.assertEqual(failed.status, "failed")
        workflow = DevelopmentWorkflow()
        workflow.submit(order())
        self.assertEqual(workflow.cancel("wo-1", "owner stopped").status, "cancelled")


if __name__ == "__main__":
    unittest.main()
