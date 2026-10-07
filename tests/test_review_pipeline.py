import unittest
from dataclasses import replace

from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.contracts.artifacts import ApprovalState
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.work_order import WorkOrderStatus
from ryzhuk_os.intake import intake_from_request
from ryzhuk_os.provenance import ArtifactPipeline, ProvenanceRecord
from ryzhuk_os.review_pipeline import ReviewDecision, ReviewPipeline, ReviewRequest


class MemoryRepo:
    def __init__(self):
        self.items = []

    def append_event(self, event):
        self.items.append(event)

    def events(self, correlation_id=""):
        return list(self.items)


def make_order():
    return intake_from_request(
        {"id": "wo-review", "objective": "review output", "riskLevel": "medium"},
        project_id="project-1",
    ).work_order


def make_artifact(order):
    return ArtifactPipeline().record(
        artifact_id="artifact-1",
        kind="code",
        uri="repo://x",
        version="1",
        content="print('ok')",
        provenance=ProvenanceRecord(
            author_role="Backend & Systems Engineer",
            work_order_id=order.id,
            project_id=order.project_id,
            model_provider="openai",
        ),
        tests=("tests/test_x.py",),
    )


class TestReviewPipeline(unittest.TestCase):
    def setUp(self):
        self.repo = MemoryRepo()
        self.bus = AgentMessageBus(self.repo)
        self.pipeline = ReviewPipeline(self.bus)
        self.order = replace(make_order(), status=WorkOrderStatus.INDEPENDENT_REVIEW)
        self.artifact = make_artifact(self.order)
        self.request = ReviewRequest(
            id="review-1",
            artifact_id=self.artifact.id,
            work_order_id=self.order.id,
            project_id=self.order.project_id,
            author_role=self.artifact.author_role,
            author_provider=self.artifact.model_provider,
            criteria=("correctness", "security"),
            evidence_refs=("test-result-1",),
            correlation_id="corr-1",
        )

    def decision(self, approved=True):
        return ReviewDecision(
            request_id=self.request.id,
            artifact_id=self.artifact.id,
            reviewer_role=self.request.reviewer_role,
            approved=approved,
            findings=() if approved else ("missing security test",),
            evidence_refs=("review-evidence-1",),
            score=9 if approved else None,
        )

    def test_submit_uses_existing_bus(self):
        message_id = self.pipeline.submit(self.request)
        pending = self.bus.pending("independent-reviewer")
        self.assertEqual([m.message_id for m in pending], [message_id])
        self.assertEqual(pending[0].type, "review_request")

    def test_approved_artifact_becomes_reviewed(self):
        updated = self.pipeline.apply_artifact(
            self.request, self.artifact, self.decision()
        )
        self.assertEqual(updated.approval_state, ApprovalState.REVIEWED)

    def test_rejected_artifact_is_rejected(self):
        updated = self.pipeline.apply_artifact(
            self.request, self.artifact, self.decision(False)
        )
        self.assertEqual(updated.approval_state, ApprovalState.REJECTED)

    def test_wrong_artifact_is_blocked(self):
        decision = replace(self.decision(), artifact_id="other")
        with self.assertRaisesRegex(ContractValidationError, "artifact"):
            self.pipeline.validate_decision(self.request, self.artifact, decision)

    def test_wrong_reviewer_is_blocked(self):
        decision = replace(self.decision(), reviewer_role="Backend & Systems Engineer")
        with self.assertRaisesRegex(ContractValidationError, "reviewer role"):
            self.pipeline.validate_decision(self.request, self.artifact, decision)

    def test_approved_order_moves_only_to_integration_review(self):
        updated = self.pipeline.apply_work_order(
            self.order, request=self.request, decision=self.decision()
        )
        self.assertEqual(updated.status, WorkOrderStatus.INTEGRATION_REVIEW)
        self.assertNotEqual(updated.status, WorkOrderStatus.RELEASED)

    def test_rejected_order_is_rejected(self):
        updated = self.pipeline.apply_work_order(
            self.order, request=self.request, decision=self.decision(False)
        )
        self.assertEqual(updated.status, WorkOrderStatus.REJECTED)

    def test_review_requires_evidence(self):
        request = replace(self.request, evidence_refs=())
        decision = replace(self.decision(), evidence_refs=())
        with self.assertRaisesRegex(ContractValidationError, "evidence"):
            self.pipeline.validate_decision(request, self.artifact, decision)


if __name__ == "__main__":
    unittest.main()
