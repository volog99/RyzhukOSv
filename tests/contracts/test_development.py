import unittest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.development import (
    DevelopmentResult,
    EvidenceRef,
    StructuredFailure,
)

HASH = "a" * 64


def evidence() -> EvidenceRef:
    return EvidenceRef(
        evidence_id="ev-1",
        work_order_id="wo-1",
        run_id="run-1",
        kind="test-log",
        uri="artifact://run-1/test.log",
        sha256=HASH,
        created_at="2026-09-24T12:00:00Z",
        redacted=True,
    )


def result(**changes) -> DevelopmentResult:
    values = {
        "work_order_id": "wo-1",
        "run_id": "run-1",
        "status": "succeeded",
        "workspace_id": "ws-1",
        "branch": "ryzhuk/wo-1",
        "changed_files": ("src/main.py",),
        "evidence": (evidence(),),
        "failure": None,
        "approval_request_id": None,
        "created_at": "2026-09-24T12:00:00Z",
        "finished_at": "2026-09-24T12:01:00Z",
    }
    values.update(changes)
    return DevelopmentResult(**values)


class TestDevelopmentContracts(unittest.TestCase):
    def test_result_round_trip_preserves_every_field(self):
        original = result()
        self.assertEqual(decode_contract(encode_contract(original)), original)

    def test_succeeded_requires_evidence(self):
        with self.assertRaisesRegex(ContractValidationError, "evidence"):
            result(evidence=())

    def test_awaiting_approval_requires_request(self):
        with self.assertRaisesRegex(ContractValidationError, "approval"):
            result(status="awaiting_approval", approval_request_id=None)

    def test_failed_requires_structured_failure(self):
        with self.assertRaisesRegex(ContractValidationError, "failure"):
            result(
                status="failed",
                evidence=(),
                failure=None,
                finished_at="2026-09-24T12:01:00Z",
            )

    def test_absolute_and_parent_paths_are_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "changed_files"):
            result(changed_files=("../outside.py",))
        with self.assertRaisesRegex(ContractValidationError, "changed_files"):
            result(changed_files=("/outside.py",))

    def test_sha256_must_be_lowercase_hex(self):
        with self.assertRaisesRegex(ContractValidationError, "sha256"):
            EvidenceRef(
                evidence_id="ev-1",
                work_order_id="wo-1",
                run_id="run-1",
                kind="diff",
                uri="artifact://diff",
                sha256="A" * 64,
                created_at="2026-09-24T12:00:00Z",
                redacted=True,
            )

    def test_failure_round_trip(self):
        failure = StructuredFailure(
            code="MODEL_OFFLINE",
            stage="model",
            message="local model unavailable",
            retryable=True,
            requires_owner=False,
            details={"endpoint": "127.0.0.1"},
        )
        restored = decode_contract(
            encode_contract(result(status="failed", evidence=(), failure=failure))
        )
        self.assertEqual(restored.failure, failure)


if __name__ == "__main__":
    unittest.main()
