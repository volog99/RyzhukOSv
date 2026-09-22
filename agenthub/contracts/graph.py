from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now
from .research import TrustLevel


@dataclass(frozen=True)
class KnowledgeNode:
    """Un nodo del System Knowledge Graph (§12): un gemello digitale interrogabile.

    Ogni nodo conserva provenienza, trust level e validita' temporale. Il
    contenuto non diventa istruzione: resta dato con la sua attendibilita'.
    """

    id: str
    kind: str
    label: str
    provenance: str
    trust_level: TrustLevel
    valid_from: str
    valid_until: str = ""
    payload: dict = field(default_factory=dict)
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "knowledge-node"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("kind", self.kind)
        require_text("label", self.label)
        require_text("provenance", self.provenance)
        require_text("valid_from", self.valid_from)
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "label": self.label,
            "provenance": self.provenance,
            "trustLevel": self.trust_level.value,
            "validFrom": self.valid_from,
            "validUntil": self.valid_until,
            "payload": self.payload,
            "revision": self.revision,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "KnowledgeNode":
        return cls(
            id=str(data.get("id", "")),
            kind=str(data.get("kind", "")),
            label=str(data.get("label", "")),
            provenance=str(data.get("provenance", "")),
            trust_level=TrustLevel(str(data.get("trustLevel", ""))),
            valid_from=str(data.get("validFrom", "")),
            valid_until=str(data.get("validUntil", "")),
            payload=dict(data.get("payload", {})),
            revision=int(data.get("revision", 0)),
            created_at=str(data.get("createdAt", utc_now())),
            updated_at=str(data.get("updatedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class KnowledgeEdge:
    """Un arco fra due nodi del grafo, con la relazione e la sua provenienza."""

    id: str
    source: str
    target: str
    relation: str
    provenance: str
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "knowledge-edge"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("source", self.source)
        require_text("target", self.target)
        require_text("relation", self.relation)
        require_text("provenance", self.provenance)
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source": self.source,
            "target": self.target,
            "relation": self.relation,
            "provenance": self.provenance,
            "revision": self.revision,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "KnowledgeEdge":
        return cls(
            id=str(data.get("id", "")),
            source=str(data.get("source", "")),
            target=str(data.get("target", "")),
            relation=str(data.get("relation", "")),
            provenance=str(data.get("provenance", "")),
            revision=int(data.get("revision", 0)),
            created_at=str(data.get("createdAt", utc_now())),
            updated_at=str(data.get("updatedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(KnowledgeNode.CONTRACT_TYPE, "1.0", KnowledgeNode)
register_contract(KnowledgeEdge.CONTRACT_TYPE, "1.0", KnowledgeEdge)
