"""L'orchestratore di training locale con adapter simulati (fixture CI).

I veri adapter Transformers/PEFT/TRL non sono nello stack: qui si definiscono il
ciclo di vita del job (queued → running → completed/failed/cancelled), il
checkpoint/resume/cancel e un adapter di fixture deterministico. Il training non
scrive mai su Stable: il risultato viene pubblicato solo sullo slot Candidate.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from ryzhuk_os.contracts.common import ContractValidationError, require_text, utc_now
from ryzhuk_os.contracts.model_management import ModelArtifact
from ryzhuk_os.model_registry import ModelRegistry

JOB_STATUSES = ("queued", "running", "paused", "completed", "failed", "cancelled")
JOB_KINDS = ("lora", "qlora", "sft", "dpo")


@dataclass(frozen=True)
class TrainingJob:
    id: str
    kind: str
    base_artifact_id: str
    seed: int = 0
    status: str = "queued"
    checkpoint: str = ""
    metrics: dict = field(default_factory=dict)
    failure: str = ""
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        require_text("id", self.id)
        if self.kind not in JOB_KINDS:
            raise ContractValidationError("unknown job kind: " + self.kind)
        require_text("base_artifact_id", self.base_artifact_id)
        if self.status not in JOB_STATUSES:
            raise ContractValidationError("unknown job status: " + self.status)


class FixtureAdapter:
    """Un trainer simulato, deterministico, che produce checkpoint e metriche."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def train(self, job: TrainingJob, checkpoint: str = "") -> dict:
        if self.fail:
            raise RuntimeError("simulated training failure")
        step = job.seed + 1
        resume_step = int(checkpoint.split("-")[-1]) + 1 if checkpoint else step
        return {
            "loss": round(1.0 / resume_step, 4),
            "steps": resume_step,
            "checkpoint": f"ckpt-{job.id}-{resume_step}",
        }


class TrainingOrchestrator:
    def __init__(self, registry: ModelRegistry) -> None:
        self.registry = registry
        self._jobs: dict[str, TrainingJob] = {}

    def submit(self, job: TrainingJob) -> TrainingJob:
        if job.id in self._jobs:
            raise ContractValidationError("duplicate job id: " + job.id)
        if not self.registry.artifact(job.base_artifact_id):
            raise ContractValidationError(
                "unknown base artifact: " + job.base_artifact_id
            )
        self._jobs[job.id] = job
        return job

    def run(self, job_id: str, adapter: FixtureAdapter) -> TrainingJob:
        job = self._require(job_id)
        if job.status != "queued":
            raise ContractValidationError("only a queued job can be run")
        return self._execute(job_id, adapter, checkpoint="")

    def resume(self, job_id: str, adapter: FixtureAdapter | None = None) -> TrainingJob:
        job = self._require(job_id)
        if not job.checkpoint:
            raise ContractValidationError("no checkpoint to resume from")
        return self._execute(
            job_id, adapter or FixtureAdapter(), checkpoint=job.checkpoint
        )

    def _execute(
        self, job_id: str, adapter: FixtureAdapter, checkpoint: str
    ) -> TrainingJob:
        job = self._require(job_id)
        running = replace(job, status="running")
        self._jobs[job_id] = running
        try:
            metrics = adapter.train(
                running, checkpoint=checkpoint or running.checkpoint
            )
        except Exception as exc:  # noqa: BLE001
            failed = replace(running, status="failed", failure=str(exc))
            self._jobs[job_id] = failed
            return failed
        completed = replace(
            running,
            status="completed",
            metrics=metrics,
            checkpoint=metrics["checkpoint"],
        )
        self._jobs[job_id] = completed
        return completed

    def cancel(self, job_id: str) -> TrainingJob:
        job = self._require(job_id)
        cancelled = replace(job, status="cancelled")
        self._jobs[job_id] = cancelled
        return cancelled

    def publish_candidate(self, job_id: str) -> ModelArtifact:
        """Pubblica il checkpoint sul solo slot Candidate, mai su Stable."""
        job = self._require(job_id)
        if job.status != "completed":
            raise ContractValidationError("only a completed job can be published")
        artifact = ModelArtifact(
            id=f"art-{job.id}",
            hash=job.checkpoint,
            kind=job.kind,
            base_id=job.base_artifact_id,
        )
        self.registry.register(artifact)
        self.registry.set_slot("candidate", artifact.id)
        return artifact

    def job(self, job_id: str) -> TrainingJob:
        return self._require(job_id)

    def job_ids(self) -> tuple[str, ...]:
        return tuple(self._jobs)

    def _require(self, job_id: str) -> TrainingJob:
        job = self._jobs.get(job_id)
        if job is None:
            raise KeyError(job_id)
        return job
