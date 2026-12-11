from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now


class Office(str, Enum):
    """Gli uffici di un ordine. Da S03 (Uffici -> Squadre) si scrive solo DIRECTION.

    WEB, DESIGN, STRATEGY e CONTENT restano come valori di sola lettura per le
    righe gia' salvate (nessuna migrazione dei dati); `tests/test_architecture_offices.py`
    vieta di aggiungere valori o di scrivere quelli vecchi nel codice nuovo.
    """

    DIRECTION = "direction"
    WEB = "web"
    DESIGN = "design"
    STRATEGY = "strategy"
    CONTENT = "content"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class DataClassification(str, Enum):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"


class WorkOrderStatus(str, Enum):
    DRAFT = "draft"
    CLARIFIED = "clarified"
    SCOPED = "scoped"
    RISK_ASSESSED = "risk_assessed"
    PLANNED = "planned"
    APPROVED = "approved"
    QUEUED = "queued"
    RUNNING = "running"
    SELF_CHECKED = "self_checked"
    INDEPENDENT_REVIEW = "independent_review"
    INTEGRATION_REVIEW = "integration_review"
    RELEASE_CANDIDATE = "release_candidate"
    HUMAN_APPROVAL = "human_approval"
    RELEASED = "released"
    VERIFIED = "verified"
    CLOSED = "closed"
    WAITING_INPUT = "waiting_input"
    WAITING_DEPENDENCY = "waiting_dependency"
    RETRY_SCHEDULED = "retry_scheduled"
    COMPENSATING = "compensating"
    ROLLED_BACK = "rolled_back"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    FAILED = "failed"
    QUARANTINED = "quarantined"
    # Aggiunti in coda, non nel punto logico del flusso: `durable.NORMATIVE_ORDER`
    # prende i primi 16 valori dell'enum per posizione, e il flusso di sviluppo dei
    # peer (modulo `development_workflow`, poi cancellato in P1) ha bisogno di questi due stati senza
    # cambiare il percorso normativo gia' persistito.
    VERIFYING = "verifying"
    AWAITING_APPROVAL = "awaiting_approval"


@dataclass(frozen=True)
class Budget:
    max_usd: Decimal = Decimal("0")
    max_tokens: int = 0
    max_tool_calls: int = 0

    def __post_init__(self):
        if self.max_usd < 0:
            raise ContractValidationError("max_usd must be non-negative")
        if self.max_tokens < 0:
            raise ContractValidationError("max_tokens must be non-negative")
        if self.max_tool_calls < 0:
            raise ContractValidationError("max_tool_calls must be non-negative")

    def to_dict(self) -> dict:
        return {
            "maxUsd": str(self.max_usd),
            "maxTokens": self.max_tokens,
            "maxToolCalls": self.max_tool_calls,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Budget":
        return cls(
            max_usd=Decimal(str(data.get("maxUsd", "0"))),
            max_tokens=int(data.get("maxTokens", 0)),
            max_tool_calls=int(data.get("maxToolCalls", 0)),
        )


@dataclass(frozen=True)
class WorkOrder:
    id: str
    project_id: str
    requesting_office: Office
    owning_office: Office
    responsible_role: str
    objective: str
    acceptance_criteria: tuple[str, ...]
    required_evidence: tuple[str, ...]
    risk_level: RiskLevel
    data_classification: DataClassification
    inputs: dict = field(default_factory=dict)
    constraints: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    allowed_capabilities: tuple[str, ...] = ()
    forbidden_capabilities: tuple[str, ...] = ()
    budget: Budget = field(default_factory=Budget)
    deadline: str = ""
    dependencies: tuple[str, ...] = ()
    parent_id: str = ""
    status: WorkOrderStatus = WorkOrderStatus.DRAFT
    attempt: int = 0
    correlation_id: str = ""
    artifacts: tuple[str, ...] = ()
    reviews: tuple[str, ...] = ()
    approvals: tuple[str, ...] = ()
    # Lo stato da cui l'ordine e' entrato in `waiting_input`: l'unica ripresa ammessa
    # oltre a `cancelled` (spec 2.1). Vuoto fuori dalla pausa e nei dati vecchi.
    return_to: str = ""
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "work-order"

    def __post_init__(self):
        require_text("id", self.id)
        require_text("project_id", self.project_id)
        require_text("responsible_role", self.responsible_role)
        require_text("objective", self.objective)
        if not self.acceptance_criteria:
            raise ContractValidationError("acceptance_criteria must not be empty")
        if not self.required_evidence:
            raise ContractValidationError("required_evidence must not be empty")
        if self.attempt < 0:
            raise ContractValidationError("attempt must be non-negative")
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")
        if self.return_to and self.return_to not in _STATUS_VALUES:
            raise ContractValidationError("return_to must be a work order status")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "projectId": self.project_id,
            "requestingOffice": self.requesting_office.value,
            "owningOffice": self.owning_office.value,
            "responsibleRole": self.responsible_role,
            "objective": self.objective,
            "acceptanceCriteria": list(self.acceptance_criteria),
            "requiredEvidence": list(self.required_evidence),
            "riskLevel": self.risk_level.value,
            "dataClassification": self.data_classification.value,
            "inputs": self.inputs,
            "constraints": list(self.constraints),
            "assumptions": list(self.assumptions),
            "allowedCapabilities": list(self.allowed_capabilities),
            "forbiddenCapabilities": list(self.forbidden_capabilities),
            "budget": self.budget.to_dict(),
            "deadline": self.deadline,
            "dependencies": list(self.dependencies),
            "parentId": self.parent_id,
            "status": self.status.value,
            "attempt": self.attempt,
            "correlationId": self.correlation_id,
            "artifacts": list(self.artifacts),
            "reviews": list(self.reviews),
            "approvals": list(self.approvals),
            "returnTo": self.return_to,
            "revision": self.revision,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "WorkOrder":
        return cls(
            id=str(data.get("id", "")),
            project_id=str(data.get("projectId", "")),
            requesting_office=Office(str(data.get("requestingOffice", ""))),
            owning_office=Office(str(data.get("owningOffice", ""))),
            responsible_role=str(data.get("responsibleRole", "")),
            objective=str(data.get("objective", "")),
            acceptance_criteria=tuple(data.get("acceptanceCriteria", ())),
            required_evidence=tuple(data.get("requiredEvidence", ())),
            risk_level=RiskLevel(str(data.get("riskLevel", ""))),
            data_classification=DataClassification(str(data.get("dataClassification", ""))),
            inputs=dict(data.get("inputs", {})),
            constraints=tuple(data.get("constraints", ())),
            assumptions=tuple(data.get("assumptions", ())),
            allowed_capabilities=tuple(data.get("allowedCapabilities", ())),
            forbidden_capabilities=tuple(data.get("forbiddenCapabilities", ())),
            budget=Budget.from_dict(data.get("budget", {})),
            deadline=str(data.get("deadline", "")),
            dependencies=tuple(data.get("dependencies", ())),
            parent_id=str(data.get("parentId", "")),
            status=WorkOrderStatus(str(data.get("status", WorkOrderStatus.DRAFT.value))),
            attempt=int(data.get("attempt", 0)),
            correlation_id=str(data.get("correlationId", "")),
            artifacts=tuple(data.get("artifacts", ())),
            reviews=tuple(data.get("reviews", ())),
            approvals=tuple(data.get("approvals", ())),
            return_to=str(data.get("returnTo") or ""),
            revision=int(data.get("revision", 0)),
            created_at=str(data.get("createdAt", utc_now())),
            updated_at=str(data.get("updatedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(WorkOrder.CONTRACT_TYPE, "1.0", WorkOrder)

_STATUS_VALUES = frozenset(status.value for status in WorkOrderStatus)

# Riprese ammesse da una pausa dei dati vecchi, scritti senza `return_to`: le
# uscite che la tabella prevedeva prima di MZ0b.
_USCITE_SENZA_PROVENIENZA = frozenset({"clarified", "scoped"})


def uscita_waiting_input_ammessa(return_to: str, target: str) -> bool:
    """Da `waiting_input` si esce solo verso la provenienza o `cancelled`."""
    if target == WorkOrderStatus.CANCELLED.value:
        return True
    if not return_to:
        return target in _USCITE_SENZA_PROVENIENZA
    return target == return_to
