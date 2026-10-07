"""Governed model compute/release bridge."""

from .release_gate import ReleaseDecision, ReleaseGate
from .model_registry import ModelRegistry
from .model_attestation import attest_artifact
from .contracts.model_management import ModelArtifact, RemoteComputeLease
from .contracts.common import ContractValidationError
from .compute_router import ComputeRouter
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelComputePlan:
    target: str
    required_vram_gb: float
    required_ram_gb: float
    reason: str
    lease_id: str = ""

    def to_dict(self) -> dict:
        return {
            "target": self.target,
            "requiredVramGb": self.required_vram_gb,
            "requiredRamGb": self.required_ram_gb,
            "reason": self.reason,
            "leaseId": self.lease_id,
        }


class GovernedModelPipeline:
    def __init__(
        self, registry: ModelRegistry, *, release_gate: ReleaseGate | None = None
    ) -> None:
        self.registry = registry
        self.release_gate = release_gate or ReleaseGate()

    def plan_compute(
        self,
        *,
        required_vram_gb: float,
        required_ram_gb: float,
        local_vram_gb: float,
        local_ram_gb: float,
        lease: RemoteComputeLease | None = None,
    ) -> ModelComputePlan:
        router = ComputeRouter(local_vram_gb, local_ram_gb)
        decision = router.plan({"vramGb": required_vram_gb, "ramGb": required_ram_gb})
        remote = router.require_remote_lease(decision, lease)
        return ModelComputePlan(
            decision.target,
            decision.required_vram_gb,
            decision.required_ram_gb,
            decision.reason,
            remote.id if remote else "",
        )

    def candidate(
        self, artifact: ModelArtifact, *, execution: str = "local", lease_id: str = ""
    ) -> dict:
        attestation = attest_artifact(artifact, execution=execution, lease_id=lease_id)
        self.registry.register(artifact)
        self.registry.set_slot("candidate", artifact.id)
        return {**artifact.to_dict(), "attestation": attestation.to_dict()}

    def evaluate_release(
        self, artifact_id: str, *, review_approved: bool, evidence: tuple[str, ...] = ()
    ) -> ReleaseDecision:
        artifact = self.registry.artifact(artifact_id)
        if artifact is None:
            raise ContractValidationError("unknown model artifact: " + artifact_id)
        return self.release_gate.evaluate(
            artifact,
            review_approved=review_approved,
            evidence=evidence,
            approval_state="approved" if review_approved else "draft",
        )

    def promote(
        self,
        artifact_id: str,
        *,
        review_approved: bool,
        evidence: tuple[str, ...] = (),
        owner_approved: bool = False,
    ) -> dict:
        if self.registry.slot("candidate").artifact_id != artifact_id:
            raise ContractValidationError("artifact is not the current candidate")
        decision = self.evaluate_release(
            artifact_id, review_approved=review_approved, evidence=evidence
        )
        self.release_gate.record(decision, actor="model-pipeline")
        if not decision.allowed:
            raise ContractValidationError(
                "release blocked: " + "; ".join(decision.reasons)
            )
        if not owner_approved:
            raise ContractValidationError(
                "owner approval is required for model promotion"
            )
        return self.registry.promote(owner_approved=True)
