"""Contratti immutabili del Project Intelligence Fabric.

Il dominio non riusa il System Knowledge Graph del Governor: quello descrive
l'applicazione Ryzhuk, questo descrive un progetto collegato. I due possono
condividere evidenze, audit e UI, ma non diventano una fonte di verità unica.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from typing import Literal

from ryzhuk_os.contracts.common import (
    ContractValidationError,
    canonical_json,
    require_text,
    utc_now,
)

ClaimStatus = Literal[
    "observed",
    "declared",
    "verified",
    "inferred",
    "decided",
    "proposed",
    "stale",
    "conflicting",
    "rejected",
]
CLAIM_STATUSES = frozenset(
    (
        "observed",
        "declared",
        "verified",
        "inferred",
        "decided",
        "proposed",
        "stale",
        "conflicting",
        "rejected",
    )
)


class ProjectIntelligenceError(ContractValidationError):
    """Errore stabile del dominio, serializzabile senza perdere il codice."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class EvidenceRef:
    evidence_id: str
    content_hash: str
    kind: str
    source: str = ""

    def __post_init__(self) -> None:
        require_text("evidence_id", self.evidence_id)
        if len(self.content_hash) != 64 or any(
            c not in "0123456789abcdef" for c in self.content_hash.lower()
        ):
            raise ProjectIntelligenceError(
                "PI_VALIDATION", "evidence hash must be sha256"
            )
        require_text("kind", self.kind)

    def to_dict(self) -> dict:
        return {
            "id": self.evidence_id,
            "contentHash": self.content_hash,
            "kind": self.kind,
            "source": self.source,
        }


@dataclass(frozen=True)
class KnowledgeEntity:
    entity_id: str
    project_id: str
    kind: str
    label: str
    branch: str = "main"
    revision: int = 1
    metadata: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name, value in (
            ("entity_id", self.entity_id),
            ("project_id", self.project_id),
            ("kind", self.kind),
            ("label", self.label),
            ("branch", self.branch),
        ):
            require_text(name, value)
        if self.revision < 1:
            raise ProjectIntelligenceError(
                "PI_VALIDATION", "entity revision must be positive"
            )

    def to_dict(self) -> dict:
        return {
            "id": self.entity_id,
            "projectId": self.project_id,
            "kind": self.kind,
            "label": self.label,
            "branch": self.branch,
            "revision": self.revision,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class KnowledgeRelation:
    relation_id: str
    project_id: str
    source_id: str
    target_id: str
    relation: str
    branch: str = "main"

    def __post_init__(self) -> None:
        for name, value in (
            ("relation_id", self.relation_id),
            ("project_id", self.project_id),
            ("source_id", self.source_id),
            ("target_id", self.target_id),
            ("relation", self.relation),
        ):
            require_text(name, value)
        if self.source_id == self.target_id:
            raise ProjectIntelligenceError(
                "PI_VALIDATION", "a relation cannot point to itself"
            )

    def to_dict(self) -> dict:
        return {
            "id": self.relation_id,
            "projectId": self.project_id,
            "sourceId": self.source_id,
            "targetId": self.target_id,
            "relation": self.relation,
            "branch": self.branch,
        }


@dataclass(frozen=True)
class KnowledgeClaim:
    claim_id: str
    project_id: str
    statement: str
    status: ClaimStatus
    branch: str = "main"
    confidence: float = 0.0
    evidence: tuple[EvidenceRef, ...] = ()
    revision: int = 1
    observed_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        for name, value in (
            ("claim_id", self.claim_id),
            ("project_id", self.project_id),
            ("statement", self.statement),
            ("branch", self.branch),
        ):
            require_text(name, value)
        if self.status not in CLAIM_STATUSES:
            raise ProjectIntelligenceError(
                "PI_VALIDATION", "unknown claim status: " + str(self.status)
            )
        if not 0 <= self.confidence <= 1:
            raise ProjectIntelligenceError(
                "PI_VALIDATION", "claim confidence must be between 0 and 1"
            )
        if self.status == "verified" and not self.evidence:
            raise ProjectIntelligenceError(
                "PI_VALIDATION", "verified claims require evidence"
            )
        if self.revision < 1:
            raise ProjectIntelligenceError(
                "PI_VALIDATION", "claim revision must be positive"
            )

    def to_dict(self) -> dict:
        return {
            "id": self.claim_id,
            "projectId": self.project_id,
            "statement": self.statement,
            "status": self.status,
            "branch": self.branch,
            "confidence": self.confidence,
            "evidence": [e.to_dict() for e in self.evidence],
            "revision": self.revision,
            "observedAt": self.observed_at,
        }


@dataclass(frozen=True)
class ChangeSet:
    project_id: str
    change_id: str
    paths: tuple[str, ...]
    branch: str = "main"
    commit: str = ""

    def __post_init__(self) -> None:
        require_text("project_id", self.project_id)
        require_text("change_id", self.change_id)
        if not self.paths or any(
            not p or p.startswith("/") or ".." in p.replace("\\", "/").split("/")
            for p in self.paths
        ):
            raise ProjectIntelligenceError(
                "PI_VALIDATION", "changeset paths must be safe relative paths"
            )

    def fingerprint(self) -> str:
        return sha256(canonical_json(self.to_dict()).encode()).hexdigest()

    def to_dict(self) -> dict:
        return {
            "projectId": self.project_id,
            "id": self.change_id,
            "paths": list(self.paths),
            "branch": self.branch,
            "commit": self.commit,
        }
