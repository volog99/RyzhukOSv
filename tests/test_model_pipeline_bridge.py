import unittest

from ryzhuk_os.contracts.model_management import ModelArtifact, RemoteComputeLease
from ryzhuk_os.model_pipeline_bridge import GovernedModelPipeline
from ryzhuk_os.model_registry import ModelRegistry


class GovernedModelPipelineTests(unittest.TestCase):
    def setUp(self):
        self.registry = ModelRegistry()
        self.pipeline = GovernedModelPipeline(self.registry)

    def test_local_plan(self):
        plan = self.pipeline.plan_compute(
            required_vram_gb=4, required_ram_gb=8, local_vram_gb=8, local_ram_gb=32
        )
        self.assertEqual(plan.target, "local")
        self.assertEqual(plan.lease_id, "")

    def test_remote_plan_requires_lease(self):
        with self.assertRaises(Exception):
            self.pipeline.plan_compute(
                required_vram_gb=16,
                required_ram_gb=64,
                local_vram_gb=8,
                local_ram_gb=32,
            )
        lease = RemoteComputeLease(
            id="l1",
            provider="runpod",
            instance="gpu",
            expires_at="9999-12-31T00:00:00Z",
            operations=("run",),
        )
        plan = self.pipeline.plan_compute(
            required_vram_gb=16,
            required_ram_gb=64,
            local_vram_gb=8,
            local_ram_gb=32,
            lease=lease,
        )
        self.assertEqual(plan.target, "remote")
        self.assertEqual(plan.lease_id, "l1")

    def test_release_requires_review_evidence_and_owner(self):
        artifact = ModelArtifact(
            id="candidate-1",
            hash="a" * 64,
            kind="lora",
            base_id="base-1",
            provenance=("run-1",),
        )
        self.pipeline.candidate(artifact)
        with self.assertRaises(Exception):
            self.pipeline.promote(
                "candidate-1",
                review_approved=True,
                evidence=("eval-1",),
                owner_approved=False,
            )
        with self.assertRaises(Exception):
            self.pipeline.promote(
                "candidate-1",
                review_approved=False,
                evidence=("eval-1",),
                owner_approved=True,
            )
        slots = self.pipeline.promote(
            "candidate-1",
            review_approved=True,
            evidence=("eval-1",),
            owner_approved=True,
        )
        self.assertEqual(slots["stable"], "candidate-1")


if __name__ == "__main__":
    unittest.main()
