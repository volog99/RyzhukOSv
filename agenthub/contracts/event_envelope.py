"""L'envelope evento dell'Experience Lake (Pacchetto 5).

Complementa (non sostituisce) l'`EventEnvelope` generico di `contracts/events.py`:
aggiunge sensibilità, provenienza, qualità, verifica e training_eligibility per
governare ciò che può diventare dato di training. ID deterministico dal contenuto.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text

SENSITIVITIES = ("public", "internal", "sensitive", "restricted")
TRAINING_ELIGIBILITY = ("undecided", "eligible", "approved", "excluded", "revoked")


def deterministic_id(event_type: str, timestamp: str, content_hash: str) -> str:
    raw = (event_type + "|" + timestamp + "|" + content_hash).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def is_iso_timestamp(value: str) -> bool:
    return len(value) >= 10 and value[4] == "-" and value[7] == "-"


@dataclass(frozen=True)
class ExperienceEvent:
    event_id: str
    timestamp: str
    trace_id: str
    event_type: str
    parent_event_id: str = ""
    session_id: str = ""
    mission_id: str = ""
    office_id: str = ""
    agent_id: str = ""
    model_id: str = ""
    provider_id: str = ""
    source: str = ""
    input_refs: tuple[str, ...] = ()
    output_refs: tuple[str, ...] = ()
    memory_refs: tuple[str, ...] = ()
    tool_refs: tuple[str, ...] = ()
    sensitivity: str = "internal"
    provenance: tuple[str, ...] = ()
    quality: dict = field(default_factory=dict)
    verification: dict = field(default_factory=dict)
    training_eligibility: str = "undecided"
    retention: str = ""
    content_hash: str = ""
    schema_version: str = "1.0"
    CONTRACT_TYPE: ClassVar[str] = "experience-event"

    def __post_init__(self) -> None:
        require_text("event_id", self.event_id)
        require_text("timestamp", self.timestamp)
        require_text("trace_id", self.trace_id)
        require_text("event_type", self.event_type)
        if not is_iso_timestamp(self.timestamp):
            raise ContractValidationError("malformed timestamp: " + self.timestamp)
        if self.sensitivity not in SENSITIVITIES:
            raise ContractValidationError("unknown sensitivity: " + self.sensitivity)
        if self.training_eligibility not in TRAINING_ELIGIBILITY:
            raise ContractValidationError(
                "unknown training_eligibility: " + self.training_eligibility
            )

    def to_dict(self) -> dict:
        return {
            "eventId": self.event_id,
            "timestamp": self.timestamp,
            "traceId": self.trace_id,
            "eventType": self.event_type,
            "parentEventId": self.parent_event_id,
            "sessionId": self.session_id,
            "missionId": self.mission_id,
            "officeId": self.office_id,
            "agentId": self.agent_id,
            "modelId": self.model_id,
            "providerId": self.provider_id,
            "source": self.source,
            "inputRefs": list(self.input_refs),
            "outputRefs": list(self.output_refs),
            "memoryRefs": list(self.memory_refs),
            "toolRefs": list(self.tool_refs),
            "sensitivity": self.sensitivity,
            "provenance": list(self.provenance),
            "quality": self.quality,
            "verification": self.verification,
            "trainingEligibility": self.training_eligibility,
            "retention": self.retention,
            "contentHash": self.content_hash,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ExperienceEvent":
        return cls(
            event_id=str(data.get("eventId", "")),
            timestamp=str(data.get("timestamp", "")),
            trace_id=str(data.get("traceId", "")),
            event_type=str(data.get("eventType", "")),
            parent_event_id=str(data.get("parentEventId", "")),
            session_id=str(data.get("sessionId", "")),
            mission_id=str(data.get("missionId", "")),
            office_id=str(data.get("officeId", "")),
            agent_id=str(data.get("agentId", "")),
            model_id=str(data.get("modelId", "")),
            provider_id=str(data.get("providerId", "")),
            source=str(data.get("source", "")),
            input_refs=tuple(data.get("inputRefs", ())),
            output_refs=tuple(data.get("outputRefs", ())),
            memory_refs=tuple(data.get("memoryRefs", ())),
            tool_refs=tuple(data.get("toolRefs", ())),
            sensitivity=str(data.get("sensitivity", "internal")),
            provenance=tuple(data.get("provenance", ())),
            quality=dict(data.get("quality", {})),
            verification=dict(data.get("verification", {})),
            training_eligibility=str(data.get("trainingEligibility", "undecided")),
            retention=str(data.get("retention", "")),
            content_hash=str(data.get("contentHash", "")),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(ExperienceEvent.CONTRACT_TYPE, "1.0", ExperienceEvent)
