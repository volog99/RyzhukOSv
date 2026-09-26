from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now


class TrustLevel(str, Enum):
    PRIMARY_SOURCE = "primary_source"
    INDEPENDENT_CONFIRMATION = "independent_confirmation"
    HYPOTHESIS = "hypothesis"
    UNCONFIRMED = "unconfirmed"
    POTENTIALLY_HOSTILE = "potentially_hostile"


class QuarantineState(str, Enum):
    NONE = "none"
    QUARANTINED = "quarantined"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass(frozen=True)
class ResearchCandidate:
    id: str
    project_id: str
    source: str
    author: str
    url: str
    date: str
    version: str
    license: str
    trust_level: TrustLevel
    quarantine_state: QuarantineState
    value_hypothesis: str = ""
    acquired_content: str = ""
    compatibility: str = ""
    maintenance: str = ""
    reputation: str = ""
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "research-candidate"

    def __post_init__(self):
        require_text("id", self.id)
        require_text("project_id", self.project_id)
        require_text("source", self.source)
        require_text("author", self.author)
        require_text("url", self.url)
        require_text("date", self.date)
        require_text("version", self.version)
        require_text("license", self.license)
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "projectId": self.project_id,
            "source": self.source,
            "author": self.author,
            "url": self.url,
            "date": self.date,
            "version": self.version,
            "license": self.license,
            "trustLevel": self.trust_level.value,
            "quarantineState": self.quarantine_state.value,
            "valueHypothesis": self.value_hypothesis,
            "acquiredContent": self.acquired_content,
            "compatibility": self.compatibility,
            "maintenance": self.maintenance,
            "reputation": self.reputation,
            "revision": self.revision,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ResearchCandidate":
        return cls(
            id=str(data.get("id", "")),
            project_id=str(data.get("projectId", "")),
            source=str(data.get("source", "")),
            author=str(data.get("author", "")),
            url=str(data.get("url", "")),
            date=str(data.get("date", "")),
            version=str(data.get("version", "")),
            license=str(data.get("license", "")),
            trust_level=TrustLevel(str(data.get("trustLevel", ""))),
            quarantine_state=QuarantineState(str(data.get("quarantineState", ""))),
            value_hypothesis=str(data.get("valueHypothesis", "")),
            acquired_content=str(data.get("acquiredContent", "")),
            compatibility=str(data.get("compatibility", "")),
            maintenance=str(data.get("maintenance", "")),
            reputation=str(data.get("reputation", "")),
            revision=int(data.get("revision", 0)),
            created_at=str(data.get("createdAt", utc_now())),
            updated_at=str(data.get("updatedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(ResearchCandidate.CONTRACT_TYPE, "1.0", ResearchCandidate)
