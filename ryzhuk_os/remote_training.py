"""Governed remote-training orchestration.

Closes the previous gap between remote compute governance and an actual job
submission. The service owns the lifecycle contract; provider adapters own I/O.
A remote job cannot start without an active RemoteComputeLease and the resulting
artifact cannot enter the model registry without SHA-256 attestation.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Protocol

from .contracts.model_management import ModelArtifact, RemoteComputeLease
from .model_attestation import attest_artifact
from .model_pipeline_bridge import GovernedModelPipeline
from .remote_executor import lease_active, require_lease


class RemoteTrainingError(RuntimeError):
    pass


@dataclass(frozen=True)
class RemoteTrainingJob:
    job_id: str
    recipe_id: str
    dataset_id: str
    base_artifact_id: str
    provider: str
    instance: str
    command: str
    lease_id: str
    status: str = "planned"
    artifact_id: str = ""
    artifact_sha256: str = ""
    error: str = ""

    def to_dict(self):
        return asdict(self)


class RemoteTrainingAdapter(Protocol):
    def run(self, lease: RemoteComputeLease, command: str) -> dict[str, Any]: ...


class RemoteTrainingService:
    """Provider-neutral remote trainer with fail-closed admission."""

    def __init__(
        self,
        pipeline: GovernedModelPipeline,
        *,
        audit: Callable[[dict[str, Any]], None] | None = None,
    ):
        self.pipeline = pipeline
        self.audit = audit
        self.jobs = {}

    def submit(
        self,
        *,
        recipe_id: str,
        dataset_id: str,
        base_artifact_id: str,
        lease: RemoteComputeLease,
        command: str,
        adapter: RemoteTrainingAdapter,
        artifact_id: str = "",
        artifact_sha256: str = "",
    ) -> RemoteTrainingJob:
        require_lease(lease)
        now = datetime.now(timezone.utc).isoformat()
        if not lease_active(lease, now):
            raise RemoteTrainingError("remote compute lease is expired")
        if "run" not in lease.operations:
            raise RemoteTrainingError("lease does not permit run")
        if not command.strip():
            raise RemoteTrainingError("training command is required")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", artifact_sha256) and artifact_sha256:
            raise RemoteTrainingError("artifact_sha256 must be SHA-256")
        job = RemoteTrainingJob(
            "rt_" + uuid.uuid4().hex,
            recipe_id,
            dataset_id,
            base_artifact_id,
            lease.provider,
            lease.instance,
            command,
            lease.id,
        )
        self.jobs[job.job_id] = job
        self._emit("planned", job)
        try:
            result = adapter.run(lease, command)
            if result.get("status") not in {"completed", "submitted", "running"}:
                raise RemoteTrainingError("remote provider rejected training job")
            job = RemoteTrainingJob(
                **{
                    **asdict(job),
                    "status": str(result.get("status", "submitted")),
                    "artifact_id": artifact_id or str(result.get("artifact_id", "")),
                    "artifact_sha256": artifact_sha256
                    or str(result.get("artifact_sha256", "")),
                }
            )
            if job.status == "completed":
                self._finalize(job, lease)
            self.jobs[job.job_id] = job
            self._emit("submitted", job)
            return job
        except Exception as exc:
            job = RemoteTrainingJob(
                **{**asdict(job), "status": "failed", "error": str(exc)}
            )
            self.jobs[job.job_id] = job
            self._emit("failed", job)
            raise

    def _finalize(self, job: RemoteTrainingJob, lease: RemoteComputeLease) -> None:
        if not job.artifact_id or not job.artifact_sha256:
            raise RemoteTrainingError(
                "completed remote job must return artifact_id and SHA-256"
            )
        artifact = ModelArtifact(
            id=job.artifact_id,
            hash=job.artifact_sha256,
            kind="checkpoint",
            base_id=job.base_artifact_id,
            provenance=(
                job.base_artifact_id,
                job.recipe_id,
                job.dataset_id,
                job.artifact_sha256,
            ),
        )
        attestation = attest_artifact(artifact, execution="remote", lease_id=lease.id)
        self.pipeline.candidate(artifact)
        self._emit("attested", job, attestation=attestation.to_dict())

    def get(self, job_id: str) -> RemoteTrainingJob:
        try:
            return self.jobs[job_id]
        except KeyError as exc:
            raise RemoteTrainingError("unknown remote job") from exc

    def _emit(self, event: str, job: RemoteTrainingJob, **extra: Any) -> None:
        if self.audit:
            self.audit(
                {"event": "remote_training." + event, "job": job.to_dict(), **extra}
            )
