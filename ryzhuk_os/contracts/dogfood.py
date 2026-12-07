"""Il contratto del cambiamento dogfooding (§19).

Un cambiamento vive su un branch dedicato, passa da un reviewer indipendente,
attraversa staging e viene misurato prima/dopo. Qui c'e' la forma persistita:
le regole di transizione restano in ``ryzhuk_os.dogfooding``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now

STAGES = (
    "proposed",
    "branched",
    "reviewed",
    "staged",
    "measured",
    "approved",
    "rejected",
)


@dataclass(frozen=True)
class DogfoodChangeRecord:
    id: str
    project: str
    branch: str
    description: str
    author: str
    reviewer: str = ""
    stage: str = "proposed"
    baseline_metrics: dict = field(default_factory=dict)
    variant_metrics: dict = field(default_factory=dict)
    note: str = ""
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"
    measurement_ref: str = ""
    approver: str = ""

    CONTRACT_TYPE: ClassVar[str] = "dogfood-change"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("project", self.project)
        require_text("branch", self.branch)
        require_text("description", self.description)
        require_text("author", self.author)
        if self.stage not in STAGES:
            raise ContractValidationError("unknown dogfood stage: " + str(self.stage))
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "project": self.project,
            "branch": self.branch,
            "description": self.description,
            "author": self.author,
            "reviewer": self.reviewer,
            "stage": self.stage,
            "baselineMetrics": self.baseline_metrics,
            "variantMetrics": self.variant_metrics,
            "note": self.note,
            "revision": self.revision,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
            "measurementRef": self.measurement_ref,
            "approver": self.approver,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DogfoodChangeRecord":
        return cls(
            id=str(data.get("id", "")),
            project=str(data.get("project", "")),
            branch=str(data.get("branch", "")),
            description=str(data.get("description", "")),
            author=str(data.get("author", "")),
            reviewer=str(data.get("reviewer", "")),
            stage=str(data.get("stage", "proposed")),
            baseline_metrics=dict(data.get("baselineMetrics", {})),
            variant_metrics=dict(data.get("variantMetrics", {})),
            note=str(data.get("note", "")),
            revision=int(data.get("revision", 0)),
            created_at=str(data.get("createdAt", utc_now())),
            updated_at=str(data.get("updatedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
            measurement_ref=str(data.get("measurementRef", "")),
            approver=str(data.get("approver", "")),
        )


register_contract(DogfoodChangeRecord.CONTRACT_TYPE, "1.0", DogfoodChangeRecord)
