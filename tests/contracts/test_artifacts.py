import unittest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.artifacts import (
    ApprovalState,
    Artifact,
    Evidence,
    EvidenceKind,
)
from ryzhuk_os.contracts.common import ContractValidationError

HASH = "a" * 64


class TestArtifacts(unittest.TestCase):
    def test_artifact_round_trip_keeps_model_and_provenance(self):
        artifact = Artifact(
            id="artifact-1",
            project_id="project-1",
            work_order_id="wo-1",
            kind="source-code",
            uri="repo://branch/path.py",
            sha256=HASH,
            version="1",
            author_role="Backend Engineer",
            model_provider="openai",
            model_name="GPT",
            model_id="gpt-id",
            prompt_version="web-backend@1",
            provenance=("work-order:wo-1",),
            approval_state=ApprovalState.DRAFT,
        )
        self.assertEqual(decode_contract(encode_contract(artifact)), artifact)

    def test_invalid_hash_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "sha256"):
            Evidence(
                id="e-1",
                work_order_id="wo-1",
                kind=EvidenceKind.TEST_RESULT,
                uri="memory://result",
                sha256="not-a-hash",
                produced_by="pytest",
                summary="passed",
            )
