from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now

# Valori ammessi per le estensioni RYZHUK (allineati a `rz.event.envelope` 1.1
# e a `docs/contracts/data/event-envelope.schema.json` del sito).
ACTOR_TYPES = ("client", "ai", "owner", "tool", "system")
VISIBILITIES = ("client", "owner", "ai", "restricted")
RISKS = ("low", "medium", "high", "critical")

# Default sicuri per i campi nuovi: un evento senza indicazioni esplicite non
# dichiara un attore umano e non si apre al cliente.
DEFAULT_ACTOR_TYPE = "system"
DEFAULT_ACTOR_ID = "ryzhuk-os"
DEFAULT_VISIBILITY = "restricted"
DEFAULT_RISK = "low"

CLOUDEVENT_DATACONTENTTYPE = "application/json"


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
    # Campi con default sicuro: esistono per la conversione verso il formato
    # comune `rz.event.envelope` 1.1, senza cambiare l'interno di Ryzhuk OS.
    actor_type: str = DEFAULT_ACTOR_TYPE
    actor_id: str = DEFAULT_ACTOR_ID
    visibility: str = DEFAULT_VISIBILITY
    risk: str = DEFAULT_RISK
    project: str = ""
    division: str = ""

    CONTRACT_TYPE: ClassVar[str] = "domain-event"

    def __post_init__(self) -> None:
        if self.actor_type not in ACTOR_TYPES:
            raise ContractValidationError("unknown actor_type: " + self.actor_type)
        if self.visibility not in VISIBILITIES:
            raise ContractValidationError("unknown visibility: " + self.visibility)
        if self.risk not in RISKS:
            raise ContractValidationError("unknown risk: " + self.risk)
        if "@" in self.actor_id:
            raise ContractValidationError("actor_id must not be an email address")

    @classmethod
    def new(
        cls,
        event_type: str,
        source: str,
        subject: str,
        data: dict,
        correlation_id: str,
        causation_id: str = "",
        **extension: str,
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
            **extension,
        )

    def to_dict(self) -> dict:
        payload = {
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
        # Le estensioni compaiono solo se diverse dal default: nessun output 1.0
        # cambia quando non sono usate.
        if self.actor_type != DEFAULT_ACTOR_TYPE:
            payload["actorType"] = self.actor_type
        if self.actor_id != DEFAULT_ACTOR_ID:
            payload["actorId"] = self.actor_id
        if self.visibility != DEFAULT_VISIBILITY:
            payload["visibility"] = self.visibility
        if self.risk != DEFAULT_RISK:
            payload["risk"] = self.risk
        if self.project:
            payload["project"] = self.project
        if self.division:
            payload["division"] = self.division
        return payload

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
            actor_type=str(data.get("actorType", DEFAULT_ACTOR_TYPE)),
            actor_id=str(data.get("actorId", DEFAULT_ACTOR_ID)),
            visibility=str(data.get("visibility", DEFAULT_VISIBILITY)),
            risk=str(data.get("risk", DEFAULT_RISK)),
            project=str(data.get("project", "")),
            division=str(data.get("division", "")),
        )

    # -- adapter CloudEvents (formato comune 1.1) ------------------------

    def to_cloudevent(self) -> dict:
        """L'evento nel formato `rz.event.envelope` 1.1 (CloudEvents 1.0).

        `dataschema` è obbligatorio nel formato comune: se è vuoto si alza un
        errore esplicito invece di inventare un valore.
        """
        if not self.dataschema.strip():
            raise ContractValidationError(
                "dataschema is required by rz.event.envelope 1.1"
            )
        payload = {
            "specversion": self.specversion,
            "id": self.id,
            "source": self.source,
            "type": self.event_type,
            "time": self.time,
            "subject": self.subject,
            "datacontenttype": CLOUDEVENT_DATACONTENTTYPE,
            "dataschema": self.dataschema,
            "data": self.data,
            "correlationid": self.correlation_id,
            "rzactortype": self.actor_type,
            "rzactorid": self.actor_id,
            "rzvisibility": self.visibility,
            "rzrisk": self.risk,
            "rzschemaversion": self.schema_version,
        }
        if self.causation_id:
            payload["causationid"] = self.causation_id
        if self.project:
            payload["rzproject"] = self.project
        if self.division:
            payload["rzdivision"] = self.division
        return payload

    @classmethod
    def from_cloudevent(cls, payload: dict) -> "EventEnvelope":
        """Inverso di `to_cloudevent`: legge il formato comune 1.1."""
        return cls(
            id=str(payload.get("id", "")),
            event_type=str(payload.get("type", "")),
            source=str(payload.get("source", "")),
            subject=str(payload.get("subject", "")),
            time=str(payload.get("time", "")),
            data=dict(payload.get("data", {})),
            correlation_id=str(payload.get("correlationid", "")),
            causation_id=str(payload.get("causationid", "")),
            dataschema=str(payload.get("dataschema", "")),
            specversion=str(payload.get("specversion", "1.0")),
            schema_version=str(payload.get("rzschemaversion", "1.0")),
            actor_type=str(payload.get("rzactortype", DEFAULT_ACTOR_TYPE)),
            actor_id=str(payload.get("rzactorid", DEFAULT_ACTOR_ID)),
            visibility=str(payload.get("rzvisibility", DEFAULT_VISIBILITY)),
            risk=str(payload.get("rzrisk", DEFAULT_RISK)),
            project=str(payload.get("rzproject", "")),
            division=str(payload.get("rzdivision", "")),
        )


register_contract(EventEnvelope.CONTRACT_TYPE, "1.0", EventEnvelope)
register_contract(EventEnvelope.CONTRACT_TYPE, "1.1", EventEnvelope)
