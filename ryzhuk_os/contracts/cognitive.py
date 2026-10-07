"""Contratti cognitivi: truth labels, evidenza, verifica e Decision Record.

Il Cognitive Observatory etichetta ogni informazione come observed, declared,
inferred, verified, contradicted o unavailable. Un Decision Record è richiesto
prima delle azioni significative quando il reasoning del provider non è
disponibile. Il reasoning esposto è dichiarativo, non una prova garantita.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now

TRUTH_LABELS = (
    "observed",
    "declared",
    "inferred",
    "verified",
    "contradicted",
    "unavailable",
)

VERIFIERS = (
    "executor",
    "critic",
    "policy",
    "evidence",
    "action",
    "outcome",
    "governor",
)


def reasoning_label(reasoning_exposed: bool) -> str:
    """Il reasoning esposto è una dichiarazione; senza di esso è unavailable."""
    return "declared" if reasoning_exposed else "unavailable"


@dataclass(frozen=True)
class EvidenceReference:
    id: str
    kind: str
    ref: str
    label: str = "observed"
    summary: str = ""
    schema_version: str = "1.0"
    CONTRACT_TYPE: ClassVar[str] = "evidence-reference"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("ref", self.ref)
        if self.label not in TRUTH_LABELS:
            raise ContractValidationError("unknown truth label: " + self.label)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "ref": self.ref,
            "label": self.label,
            "summary": self.summary,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "EvidenceReference":
        return cls(
            id=str(data.get("id", "")),
            kind=str(data.get("kind", "")),
            ref=str(data.get("ref", "")),
            label=str(data.get("label", "observed")),
            summary=str(data.get("summary", "")),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class Verification:
    id: str
    verifier: str
    verdict: str
    label: str = "verified"
    evidence_refs: tuple[str, ...] = ()
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"
    CONTRACT_TYPE: ClassVar[str] = "verification"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("verdict", self.verdict)
        if self.verifier not in VERIFIERS:
            raise ContractValidationError("unknown verifier: " + self.verifier)
        if self.label not in TRUTH_LABELS:
            raise ContractValidationError("unknown truth label: " + self.label)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "verifier": self.verifier,
            "verdict": self.verdict,
            "label": self.label,
            "evidenceRefs": list(self.evidence_refs),
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Verification":
        return cls(
            id=str(data.get("id", "")),
            verifier=str(data.get("verifier", "")),
            verdict=str(data.get("verdict", "")),
            label=str(data.get("label", "verified")),
            evidence_refs=tuple(data.get("evidenceRefs", ())),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class DecisionRecord:
    id: str
    objective: str
    choice: str
    facts: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    alternatives: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()
    confidence: float = 0.0
    permissions: tuple[str, ...] = ()
    rollback: str = ""
    reasoning_exposed: bool = False
    reasoning_truncated: bool = False
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"
    CONTRACT_TYPE: ClassVar[str] = "decision-record"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("objective", self.objective)
        require_text("choice", self.choice)
        if not 0.0 <= self.confidence <= 1.0:
            raise ContractValidationError("confidence must be between 0 and 1")

    def truth_label(self) -> str:
        return reasoning_label(self.reasoning_exposed)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "objective": self.objective,
            "choice": self.choice,
            "facts": list(self.facts),
            "assumptions": list(self.assumptions),
            "alternatives": list(self.alternatives),
            "risks": list(self.risks),
            "confidence": self.confidence,
            "permissions": list(self.permissions),
            "rollback": self.rollback,
            "reasoningExposed": self.reasoning_exposed,
            "reasoningTruncated": self.reasoning_truncated,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DecisionRecord":
        return cls(
            id=str(data.get("id", "")),
            objective=str(data.get("objective", "")),
            choice=str(data.get("choice", "")),
            facts=tuple(data.get("facts", ())),
            assumptions=tuple(data.get("assumptions", ())),
            alternatives=tuple(data.get("alternatives", ())),
            risks=tuple(data.get("risks", ())),
            confidence=float(data.get("confidence", 0.0)),
            permissions=tuple(data.get("permissions", ())),
            rollback=str(data.get("rollback", "")),
            reasoning_exposed=bool(data.get("reasoningExposed", False)),
            reasoning_truncated=bool(data.get("reasoningTruncated", False)),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


for _cls in (EvidenceReference, Verification, DecisionRecord):
    register_contract(_cls.CONTRACT_TYPE, "1.0", _cls)
