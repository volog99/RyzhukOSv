"""Attestation and provenance checks for model artifacts."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.model_management import ModelArtifact

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class ArtifactAttestation:
    artifact_id: str
    sha256: str
    provenance: tuple[str, ...]
    execution: str = "local"
    lease_id: str = ""

    def to_dict(self) -> dict:
        return {
            "artifactId": self.artifact_id,
            "sha256": self.sha256,
            "provenance": list(self.provenance),
            "execution": self.execution,
            "leaseId": self.lease_id,
        }


def attest_artifact(
    artifact: ModelArtifact, *, execution: str = "local", lease_id: str = ""
) -> ArtifactAttestation:
    digest = artifact.hash.lower().strip()
    if not _SHA256.fullmatch(digest):
        raise ContractValidationError("artifact hash must be a SHA-256 digest")
    if not artifact.provenance:
        raise ContractValidationError("artifact provenance is required")
    if execution == "remote" and not lease_id:
        raise ContractValidationError("remote artifact requires a compute lease id")
    if execution not in {"local", "remote"}:
        raise ContractValidationError("unknown artifact execution mode")
    return ArtifactAttestation(
        artifact.id, digest, artifact.provenance, execution, lease_id
    )
