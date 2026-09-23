"""Contratti per il Model Self-Management (Pacchetto 4).

Stable, Candidate e Recovery sono slot distinti; ogni artefatto ha hash e
provenienza; una lease remota scade fail-closed; un profilo di capacità deriva
dai benchmark, non da auto-dichiarazioni.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now

SLOTS = ("stable", "candidate", "recovery")
ARTIFACT_KINDS = ("base", "lora", "merged", "gguf", "quantized", "checkpoint")


@dataclass(frozen=True)
class ModelArtifact:
    id: str
    hash: str
    kind: str = "base"
    base_id: str = ""
    path: str = ""
    license: str = ""
    provenance: tuple[str, ...] = ()
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"
    CONTRACT_TYPE: ClassVar[str] = "model-artifact"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("hash", self.hash)
        if self.kind not in ARTIFACT_KINDS:
            raise ContractValidationError("unknown artifact kind: " + self.kind)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "hash": self.hash,
            "kind": self.kind,
            "baseId": self.base_id,
            "path": self.path,
            "license": self.license,
            "provenance": list(self.provenance),
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ModelArtifact":
        return cls(
            id=str(data.get("id", "")),
            hash=str(data.get("hash", "")),
            kind=str(data.get("kind", "base")),
            base_id=str(data.get("baseId", "")),
            path=str(data.get("path", "")),
            license=str(data.get("license", "")),
            provenance=tuple(data.get("provenance", ())),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class ModelSlot:
    id: str  # "stable" | "candidate" | "recovery"
    artifact_id: str
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"
    CONTRACT_TYPE: ClassVar[str] = "model-slot"

    def __post_init__(self) -> None:
        if self.id not in SLOTS:
            raise ContractValidationError("unknown slot: " + self.id)
        require_text("artifact_id", self.artifact_id)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "artifactId": self.artifact_id,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ModelSlot":
        return cls(
            id=str(data.get("id", "")),
            artifact_id=str(data.get("artifactId", "")),
            updated_at=str(data.get("updatedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class DatasetManifest:
    id: str
    splits: dict = field(default_factory=dict)
    sources: tuple[str, ...] = ()
    license: str = ""
    hash: str = ""
    provenance: tuple[str, ...] = ()
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"
    CONTRACT_TYPE: ClassVar[str] = "dataset-manifest"

    def __post_init__(self) -> None:
        require_text("id", self.id)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "splits": self.splits,
            "sources": list(self.sources),
            "license": self.license,
            "hash": self.hash,
            "provenance": list(self.provenance),
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DatasetManifest":
        return cls(
            id=str(data.get("id", "")),
            splits=dict(data.get("splits", {})),
            sources=tuple(data.get("sources", ())),
            license=str(data.get("license", "")),
            hash=str(data.get("hash", "")),
            provenance=tuple(data.get("provenance", ())),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class RemoteComputeLease:
    id: str
    provider: str
    instance: str
    expires_at: str
    budget_usd: str = "0"
    operations: tuple[str, ...] = ()
    dataset_id: str = ""
    allow_terminate: bool = False
    schema_version: str = "1.0"
    CONTRACT_TYPE: ClassVar[str] = "remote-compute-lease"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("provider", self.provider)
        require_text("instance", self.instance)
        require_text("expires_at", self.expires_at)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "provider": self.provider,
            "instance": self.instance,
            "expiresAt": self.expires_at,
            "budgetUsd": self.budget_usd,
            "operations": list(self.operations),
            "datasetId": self.dataset_id,
            "allowTerminate": self.allow_terminate,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RemoteComputeLease":
        return cls(
            id=str(data.get("id", "")),
            provider=str(data.get("provider", "")),
            instance=str(data.get("instance", "")),
            expires_at=str(data.get("expiresAt", "")),
            budget_usd=str(data.get("budgetUsd", "0")),
            operations=tuple(data.get("operations", ())),
            dataset_id=str(data.get("datasetId", "")),
            allow_terminate=bool(data.get("allowTerminate", False)),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class ModelTransitionEvent:
    id: str
    from_artifact_id: str
    to_artifact_id: str
    continuity_brief: str = ""
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"
    CONTRACT_TYPE: ClassVar[str] = "model-transition-event"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("from_artifact_id", self.from_artifact_id)
        require_text("to_artifact_id", self.to_artifact_id)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "fromArtifactId": self.from_artifact_id,
            "toArtifactId": self.to_artifact_id,
            "continuityBrief": self.continuity_brief,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ModelTransitionEvent":
        return cls(
            id=str(data.get("id", "")),
            from_artifact_id=str(data.get("fromArtifactId", "")),
            to_artifact_id=str(data.get("toArtifactId", "")),
            continuity_brief=str(data.get("continuityBrief", "")),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class CapabilityProfile:
    artifact_id: str
    benchmarks: dict = field(default_factory=dict)
    recommended_autonomy: str = "observer"
    confidence: float = 0.0
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"
    CONTRACT_TYPE: ClassVar[str] = "capability-profile"

    def __post_init__(self) -> None:
        require_text("artifact_id", self.artifact_id)
        if not 0.0 <= self.confidence <= 1.0:
            raise ContractValidationError("confidence must be between 0 and 1")

    def to_dict(self) -> dict:
        return {
            "artifactId": self.artifact_id,
            "benchmarks": self.benchmarks,
            "recommendedAutonomy": self.recommended_autonomy,
            "confidence": self.confidence,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CapabilityProfile":
        return cls(
            artifact_id=str(data.get("artifactId", "")),
            benchmarks=dict(data.get("benchmarks", {})),
            recommended_autonomy=str(data.get("recommendedAutonomy", "observer")),
            confidence=float(data.get("confidence", 0.0)),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


for _cls in (
    ModelArtifact,
    ModelSlot,
    DatasetManifest,
    RemoteComputeLease,
    ModelTransitionEvent,
    CapabilityProfile,
):
    register_contract(_cls.CONTRACT_TYPE, "1.0", _cls)


def distinct_slots(artifact_id: str, *other_artifact_ids: str) -> bool:
    """Lo stesso artefatto non può stare in due slot che devono restare distinti."""
    return artifact_id not in other_artifact_ids
