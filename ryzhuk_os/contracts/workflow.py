from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now


class CompensationState(str, Enum):
    """Lo stato di una compensazione: da eseguire, eseguita o fallita."""

    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True)
class WorkflowTransition:
    """Un evento proposto da un modello o da un tool per cambiare stato.

    La sezione 8 della specifica impone che modelli e tool non impostino
    direttamente uno stato finale: propongono un evento (questo contratto) e il
    motore verifica policy ed evidenze prima di applicare la transizione.
    """

    id: str
    work_order_id: str
    actor: str
    target_status: str
    evidence: tuple[str, ...] = ()
    reason: str = ""
    idempotency_key: str = ""
    correlation_id: str = ""
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "workflow-transition"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("work_order_id", self.work_order_id)
        require_text("actor", self.actor)
        require_text("target_status", self.target_status)
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "workOrderId": self.work_order_id,
            "actor": self.actor,
            "targetStatus": self.target_status,
            "evidence": list(self.evidence),
            "reason": self.reason,
            "idempotencyKey": self.idempotency_key,
            "correlationId": self.correlation_id,
            "revision": self.revision,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "WorkflowTransition":
        return cls(
            id=str(data.get("id", "")),
            work_order_id=str(data.get("workOrderId", "")),
            actor=str(data.get("actor", "")),
            target_status=str(data.get("targetStatus", "")),
            evidence=tuple(data.get("evidence", ())),
            reason=str(data.get("reason", "")),
            idempotency_key=str(data.get("idempotencyKey", "")),
            correlation_id=str(data.get("correlationId", "")),
            revision=int(data.get("revision", 0)),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class WorkflowCheckpoint:
    """Uno snapshot durevole dello stato di un workflow.

    Viene scritto dopo ogni transizione rilevante, cosi' un crash non perde il
    lavoro gia' compiuto: la ripresa riparte dall'ultimo checkpoint salvato.
    """

    id: str
    work_order_id: str
    status: str
    position: int
    payload: dict = field(default_factory=dict)
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "workflow-checkpoint"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("work_order_id", self.work_order_id)
        require_text("status", self.status)
        if self.position < 0:
            raise ContractValidationError("position must be non-negative")
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "workOrderId": self.work_order_id,
            "status": self.status,
            "position": self.position,
            "payload": self.payload,
            "revision": self.revision,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "WorkflowCheckpoint":
        return cls(
            id=str(data.get("id", "")),
            work_order_id=str(data.get("workOrderId", "")),
            status=str(data.get("status", "")),
            position=int(data.get("position", 0)),
            payload=dict(data.get("payload", {})),
            revision=int(data.get("revision", 0)),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class CompensationRecord:
    """Un'operazione reversibile con la sua azione di annullamento.

    La compensazione e' esplicita (sezione 14): ogni operazione con side effect
    reversibile registra qui come si annulla, e il motore la esegue quando il
    workflow entra in `compensating`.
    """

    id: str
    work_order_id: str
    operation_id: str
    undo_action: str
    state: CompensationState = CompensationState.PENDING
    idempotency_key: str = ""
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "compensation-record"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("work_order_id", self.work_order_id)
        require_text("operation_id", self.operation_id)
        require_text("undo_action", self.undo_action)
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "workOrderId": self.work_order_id,
            "operationId": self.operation_id,
            "undoAction": self.undo_action,
            "state": self.state.value,
            "idempotencyKey": self.idempotency_key,
            "revision": self.revision,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CompensationRecord":
        return cls(
            id=str(data.get("id", "")),
            work_order_id=str(data.get("workOrderId", "")),
            operation_id=str(data.get("operationId", "")),
            undo_action=str(data.get("undoAction", "")),
            state=CompensationState(
                str(data.get("state", CompensationState.PENDING.value))
            ),
            idempotency_key=str(data.get("idempotencyKey", "")),
            revision=int(data.get("revision", 0)),
            created_at=str(data.get("createdAt", utc_now())),
            updated_at=str(data.get("updatedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(WorkflowTransition.CONTRACT_TYPE, "1.0", WorkflowTransition)
register_contract(WorkflowCheckpoint.CONTRACT_TYPE, "1.0", WorkflowCheckpoint)
register_contract(CompensationRecord.CONTRACT_TYPE, "1.0", CompensationRecord)
