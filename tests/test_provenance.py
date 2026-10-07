import unittest

from ryzhuk_os.contracts.artifacts import ApprovalState, EvidenceKind
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.provenance import (
    ArtifactPipeline,
    ProvenanceRecord,
    checksum,
    fingerprint,
    verify,
)


def provenance(**overrides):
    base = {
        "author_role": "Frontend/UI Engineer",
        "work_order_id": "wo-1",
        "project_id": "project-1",
        "model_provider": "Anthropic",
        "model_name": "Claude Sonnet 5",
        "model_id": "claude-sonnet-5",
        "inputs": ("design-spec@1",),
        "tool_calls": ("editor", "run_test"),
    }
    base.update(overrides)
    return ProvenanceRecord(**base)


class TestChecksum(unittest.TestCase):
    def test_checksum_is_deterministic_and_64_hex(self):
        digest = checksum("ciao")
        self.assertEqual(digest, checksum("ciao"))
        self.assertEqual(len(digest), 64)
        self.assertNotEqual(digest, checksum("ciao!"))

    def test_verify_accepts_only_the_right_content(self):
        digest = checksum("contenuto")
        self.assertTrue(verify("contenuto", digest))
        self.assertFalse(verify("contenuto alterato", digest))

    def test_fingerprint_is_stable_across_key_order(self):
        self.assertEqual(fingerprint({"a": 1, "b": 2}), fingerprint({"b": 2, "a": 1}))


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.pipeline = ArtifactPipeline()

    def record(self, content="button blu", artifact_id="art-1", version="1", **kwargs):
        return self.pipeline.record(
            artifact_id=artifact_id,
            kind="code",
            uri="file:///x",
            version=version,
            content=content,
            provenance=provenance(),
            **kwargs,
        )

    def test_record_hashes_the_content(self):
        artifact = self.record("contenuto", artifact_id="art-1")
        self.assertEqual(artifact.sha256, checksum("contenuto"))
        self.assertEqual(artifact.provenance, ())
        self.assertEqual(artifact.approval_state, ApprovalState.DRAFT)

    def test_a_new_version_links_to_the_previous_one(self):
        first = self.record("v1", artifact_id="art-1", version="1")
        second = self.record("v2", artifact_id="art-1", version="2", previous=first)
        self.assertEqual(second.provenance, (first.id, first.sha256))

    def test_identical_content_cannot_start_a_new_version(self):
        first = self.record("v1", artifact_id="art-1", version="1")
        with self.assertRaises(ContractValidationError):
            self.record("v1", artifact_id="art-1", version="2", previous=first)

    def test_evidence_is_anchored_to_the_artifact_checksum(self):
        artifact = self.record("contenuto", artifact_id="art-1")
        evidence = self.pipeline.evidence(
            evidence_id="ev-1",
            artifact=artifact,
            kind=EvidenceKind.TEST_RESULT,
            uri="file:///t",
            produced_by="SDET/QA Engineer",
            summary="verdi",
        )
        self.assertEqual(evidence.artifact_id, "art-1")
        self.assertEqual(evidence.sha256, artifact.sha256)

    def test_approval_flow_requires_review_first(self):
        artifact = self.record("contenuto", artifact_id="art-1")
        with self.assertRaises(ContractValidationError):
            self.pipeline.approve(artifact)
        reviewed = self.pipeline.review(artifact)
        self.assertEqual(reviewed.approval_state, ApprovalState.REVIEWED)
        approved = self.pipeline.approve(reviewed)
        self.assertEqual(approved.approval_state, ApprovalState.APPROVED)

    def test_the_release_signature_is_the_content_checksum(self):
        artifact = self.pipeline.approve(self.pipeline.review(self.record("contenuto")))
        self.assertEqual(
            self.pipeline.release_signature(artifact), checksum("contenuto")
        )

    def test_tamper_free_detects_a_change(self):
        artifact = self.record("contenuto", artifact_id="art-1")
        self.assertTrue(self.pipeline.tamper_free("contenuto", artifact))
        self.assertFalse(self.pipeline.tamper_free("contenuto!", artifact))

    def test_an_approved_artifact_cannot_be_rejected(self):
        artifact = self.pipeline.approve(self.pipeline.review(self.record("x")))
        with self.assertRaises(ContractValidationError):
            self.pipeline.reject(artifact)


if __name__ == "__main__":
    unittest.main()
