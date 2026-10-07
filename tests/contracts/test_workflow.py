import unittest

from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.workflow import (
    CompensationRecord,
    CompensationState,
    WorkflowCheckpoint,
    WorkflowTransition,
)


class TestWorkflowTransition(unittest.TestCase):
    def test_a_transition_requires_the_actor(self):
        with self.assertRaises(ContractValidationError):
            WorkflowTransition(
                id="t-1", work_order_id="wo-1", actor="", target_status="running"
            )

    def test_a_transition_requires_a_target(self):
        with self.assertRaises(ContractValidationError):
            WorkflowTransition(
                id="t-1", work_order_id="wo-1", actor="bot", target_status=""
            )

    def test_round_trip_preserves_evidence_and_reason(self):
        original = WorkflowTransition(
            id="t-1",
            work_order_id="wo-1",
            actor="Engineer",
            target_status="running",
            evidence=("test@1", "build@2"),
            reason="dependencies satisfied",
            idempotency_key="key-1",
            correlation_id="corr-1",
        )
        restored = WorkflowTransition.from_dict(original.to_dict())
        self.assertEqual(restored, original)

    def test_codec_round_trip(self):
        original = WorkflowTransition(
            id="t-1", work_order_id="wo-1", actor="bot", target_status="queued"
        )
        restored = decode_contract(encode_contract(original))
        self.assertEqual(restored, original)
        self.assertEqual(restored.CONTRACT_TYPE, "workflow-transition")


class TestWorkflowCheckpoint(unittest.TestCase):
    def test_position_must_be_non_negative(self):
        with self.assertRaises(ContractValidationError):
            WorkflowCheckpoint(
                id="c-1", work_order_id="wo-1", status="running", position=-1
            )

    def test_round_trip_preserves_payload(self):
        original = WorkflowCheckpoint(
            id="c-1",
            work_order_id="wo-1",
            status="running",
            position=3,
            payload={"step": "build", "artifacts": ["dist"]},
            revision=2,
        )
        restored = WorkflowCheckpoint.from_dict(original.to_dict())
        self.assertEqual(restored, original)
        self.assertEqual(restored.payload["artifacts"], ["dist"])


class TestCompensationRecord(unittest.TestCase):
    def test_requires_an_undo_action(self):
        with self.assertRaises(ContractValidationError):
            CompensationRecord(
                id="c-1", work_order_id="wo-1", operation_id="op-1", undo_action=""
            )

    def test_default_state_is_pending(self):
        record = CompensationRecord(
            id="c-1", work_order_id="wo-1", operation_id="op-1", undo_action="revert"
        )
        self.assertEqual(record.state, CompensationState.PENDING)

    def test_round_trip_preserves_state(self):
        original = CompensationRecord(
            id="c-1",
            work_order_id="wo-1",
            operation_id="op-1",
            undo_action="revert",
            state=CompensationState.COMPLETED,
            idempotency_key="k-1",
        )
        restored = CompensationRecord.from_dict(original.to_dict())
        self.assertEqual(restored, original)


if __name__ == "__main__":
    unittest.main()
