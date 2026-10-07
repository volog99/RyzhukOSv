from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now
from .work_order import Office


class HandoffStatus(str, Enum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    COMPLETED = "completed"


@dataclass(frozen=True)
class Handoff:
    """Il passaggio di consegne fra due uffici, con evidenze e accettazione."""

    id: str
    project_id: str
    work_order_id: str
    correlation_id: str
    from_office: Office
    to_office: Office
    from_role: str
    to_role: str
    deliverable: str
    acceptance: str
    evidence: tuple[str, ...]
    received_evidence: tuple[str, ...] = ()
    status: HandoffStatus = HandoffStatus.PROPOSED
    note: str = ""
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "handoff"

    def __post_init__(self):
        require_text("id", self.id)
        require_text("project_id", self.project_id)
        require_text("work_order_id", self.work_order_id)
        require_text("correlation_id", self.correlation_id)
        require_text("from_role", self.from_role)
        require_text("to_role", self.to_role)
        require_text("deliverable", self.deliverable)
        require_text("acceptance", self.acceptance)
        if self.from_office == self.to_office:
            raise ContractValidationError("a handoff must cross two different offices")
        if not self.evidence:
            raise ContractValidationError(
                "a handoff needs at least one evidence reference"
            )
        if (
            self.status in (HandoffStatus.ACCEPTED, HandoffStatus.COMPLETED)
            and not self.received_evidence
        ):
            raise ContractValidationError(
                "an accepted handoff needs the received evidence"
            )
        if self.status is HandoffStatus.REJECTED and not self.note.strip():
            raise ContractValidationError("a rejected handoff needs a reason")
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "projectId": self.project_id,
            "workOrderId": self.work_order_id,
            "correlationId": self.correlation_id,
            "fromOffice": self.from_office.value,
            "toOffice": self.to_office.value,
            "fromRole": self.from_role,
            "toRole": self.to_role,
            "deliverable": self.deliverable,
            "acceptance": self.acceptance,
            "evidence": list(self.evidence),
            "receivedEvidence": list(self.received_evidence),
            "status": self.status.value,
            "note": self.note,
            "revision": self.revision,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Handoff":
        return cls(
            id=str(data.get("id", "")),
            project_id=str(data.get("projectId", "")),
            work_order_id=str(data.get("workOrderId", "")),
            correlation_id=str(data.get("correlationId", "")),
            from_office=Office(str(data.get("fromOffice", ""))),
            to_office=Office(str(data.get("toOffice", ""))),
            from_role=str(data.get("fromRole", "")),
            to_role=str(data.get("toRole", "")),
            deliverable=str(data.get("deliverable", "")),
            acceptance=str(data.get("acceptance", "")),
            evidence=tuple(data.get("evidence", ())),
            received_evidence=tuple(data.get("receivedEvidence", ())),
            status=HandoffStatus(str(data.get("status", HandoffStatus.PROPOSED.value))),
            note=str(data.get("note", "")),
            revision=int(data.get("revision", 0)),
            created_at=str(data.get("createdAt", utc_now())),
            updated_at=str(data.get("updatedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(Handoff.CONTRACT_TYPE, "1.0", Handoff)
