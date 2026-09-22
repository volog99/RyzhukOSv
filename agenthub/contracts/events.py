from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import ClassVar

from .codec import register_contract
from .common import require_text, utc_now


@dataclass(frozen=True)
class EventEnvelope:
    id: str
    event_type: str
    source: str
    subject: str
    time: str
    data: dict
    correlation_id: str
    causation_id: str = ""
    dataschema: str = ""
    specversion: str = "1.0"
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "domain-event"

    @classmethod
    def new(
        cls,
        event_type: str,
        source: str,
        subject: str,
        data: dict,
        correlation_id: str,
        causation_id: str = "",
    ) -> "EventEnvelope":
        return cls(
            id=uuid.uuid4().hex,
            event_type=require_text("event_type", event_type),
            source=require_text("source", source),
            subject=require_text("subject", subject),
            time=utc_now(),
            data=dict(data),
            correlation_id=require_text("correlation_id", correlation_id),
            causation_id=causation_id,
        )

    def to_dict(self) -> dict:
        return {
            "specversion": self.specversion,
            "type": self.event_type,
            "source": self.source,
            "subject": self.subject,
            "id": self.id,
            "time": self.time,
            "dataschema": self.dataschema,
            "data": self.data,
            "correlationId": self.correlation_id,
            "causationId": self.causation_id,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "EventEnvelope":
        return cls(
            id=str(data.get("id", "")),
            event_type=str(data.get("type", "")),
            source=str(data.get("source", "")),
            subject=str(data.get("subject", "")),
            time=str(data.get("time", "")),
            data=dict(data.get("data", {})),
            correlation_id=str(data.get("correlationId", "")),
            causation_id=str(data.get("causationId", "")),
            dataschema=str(data.get("dataschema", "")),
            specversion=str(data.get("specversion", "1.0")),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(EventEnvelope.CONTRACT_TYPE, "1.0", EventEnvelope)
