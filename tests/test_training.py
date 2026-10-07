import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.model_management import ModelArtifact
from ryzhuk_os.model_registry import ModelRegistry
from ryzhuk_os.training import FixtureAdapter, TrainingJob, TrainingOrchestrator


class TestTrainingOrchestrator(unittest.TestCase):
    def setUp(self):
        self.registry = ModelRegistry()
        self.registry.register(ModelArtifact(id="base", hash="h0"))
        self.orchestrator = TrainingOrchestrator(self.registry)

    def _job(self, job_id="j1", kind="lora"):
        return TrainingJob(id=job_id, kind=kind, base_artifact_id="base", seed=0)

    def test_submit_requires_a_known_base_artifact(self):
        with self.assertRaises(ContractValidationError):
            self.orchestrator.submit(
                TrainingJob(id="j1", kind="lora", base_artifact_id="manca")
            )

    def test_a_successful_run_completes_with_metrics_and_checkpoint(self):
        self.orchestrator.submit(self._job())
        job = self.orchestrator.run("j1", FixtureAdapter())
        self.assertEqual(job.status, "completed")
        self.assertIn("loss", job.metrics)
        self.assertTrue(job.checkpoint.startswith("ckpt-j1-"))

    def test_a_failed_run_is_classified_as_failed(self):
        self.orchestrator.submit(self._job())
        job = self.orchestrator.run("j1", FixtureAdapter(fail=True))
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.failure, "simulated training failure")

    def test_resume_requires_a_checkpoint(self):
        self.orchestrator.submit(self._job())
        with self.assertRaises(ContractValidationError):
            self.orchestrator.resume("j1")

    def test_resume_continues_from_the_checkpoint(self):
        self.orchestrator.submit(self._job())
        self.orchestrator.run("j1", FixtureAdapter())
        job = self.orchestrator.resume("j1")
        self.assertEqual(job.status, "completed")
        self.assertGreater(job.metrics["steps"], 1)

    def test_cancel_marks_the_job_cancelled(self):
        self.orchestrator.submit(self._job())
        self.assertEqual(self.orchestrator.cancel("j1").status, "cancelled")

    def test_publish_candidate_never_touches_stable(self):
        self.registry.set_slot("stable", "base")
        self.orchestrator.submit(self._job())
        self.orchestrator.run("j1", FixtureAdapter())
        artifact = self.orchestrator.publish_candidate("j1")
        self.assertEqual(self.registry.slot("candidate").artifact_id, artifact.id)
        self.assertEqual(self.registry.slot("stable").artifact_id, "base")

    def test_publishing_an_unfinished_job_is_refused(self):
        self.orchestrator.submit(self._job())
        with self.assertRaises(ContractValidationError):
            self.orchestrator.publish_candidate("j1")


if __name__ == "__main__":
    unittest.main()
