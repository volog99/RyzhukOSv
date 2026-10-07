"""Contratti dei Behavior Profiles (RFC-005, T-008).

Tre tipi: la riga del registro profili (`rz.data.behavior_profile`, lo schema
gia' esistente in `schemas/behavior-profile.schema.json` che qui diventa
contratto registrato come lo sono gli altri), il profilo risolto per un
contesto con l'origine di ogni campo (`rz.data.resolved_profile`) e la riga di
audit che lega task, profilo, modello e costo (`rz.data.behavior_audit`).
Nessuno dei tre inventa la regola di precedenza: quella vive in
`ryzhuk_os/behavior_profiles.py`, questi ne incapsulano solo il risultato.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now


@dataclass(frozen=True)
class BehaviorProfileRecord:
    profile_id: str
    name: str
    scope: str
    version: str = "1.0.0"
    parameters: dict = field(default_factory=dict)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "behavior-profile"

    def __post_init__(self) -> None:
        require_text("profile_id", self.profile_id)
        require_text("name", self.name)
        require_text("scope", self.scope)

    def to_dict(self) -> dict:
        return {
            "profileId": self.profile_id,
            "name": self.name,
            "scope": self.scope,
            "version": self.version,
            "parameters": dict(self.parameters),
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BehaviorProfileRecord":
        return cls(
            profile_id=str(data.get("profileId", "")),
            name=str(data.get("name", "")),
            scope=str(data.get("scope", "")),
            version=str(data.get("version", "1.0.0")),
            parameters=dict(data.get("parameters") or {}),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class ResolvedProfile:
    parameters: dict = field(default_factory=dict)
    origins: dict = field(default_factory=dict)
    levels_used: tuple = ()
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "resolved-profile"

    def __post_init__(self) -> None:
        if not self.parameters:
            raise ContractValidationError(
                "un profilo risolto senza parametri non serve a niente"
            )

    def to_dict(self) -> dict:
        return {
            "parameters": dict(self.parameters),
            "origins": dict(self.origins),
            "levelsUsed": list(self.levels_used),
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ResolvedProfile":
        return cls(
            parameters=dict(data.get("parameters") or {}),
            origins=dict(data.get("origins") or {}),
            levels_used=tuple(data.get("levelsUsed") or ()),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class BehaviorAuditEntry:
    task_id: str
    profile_used: str
    model_used: str = ""
    sources_used: int = 0
    cost_usd: float = 0.0
    owner_confirmations: int = 0
    deviations: str = ""
    result: str = "unknown"
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "behavior-audit"

    def __post_init__(self) -> None:
        require_text("profile_used", self.profile_used)
        if self.cost_usd < 0:
            raise ContractValidationError("il costo non puo' essere negativo")

    def to_dict(self) -> dict:
        return {
            "taskId": self.task_id,
            "profileUsed": self.profile_used,
            "modelUsed": self.model_used,
            "sourcesUsed": self.sources_used,
            "costUsd": self.cost_usd,
            "ownerConfirmations": self.owner_confirmations,
            "deviations": self.deviations,
            "result": self.result,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BehaviorAuditEntry":
        return cls(
            task_id=str(data.get("taskId", "")),
            profile_used=str(data.get("profileUsed", "")),
            model_used=str(data.get("modelUsed", "")),
            sources_used=int(data.get("sourcesUsed", 0)),
            cost_usd=float(data.get("costUsd", 0.0)),
            owner_confirmations=int(data.get("ownerConfirmations", 0)),
            deviations=str(data.get("deviations", "")),
            result=str(data.get("result", "unknown")),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(BehaviorProfileRecord.CONTRACT_TYPE, "1.0", BehaviorProfileRecord)
register_contract(ResolvedProfile.CONTRACT_TYPE, "1.0", ResolvedProfile)
register_contract(BehaviorAuditEntry.CONTRACT_TYPE, "1.0", BehaviorAuditEntry)
