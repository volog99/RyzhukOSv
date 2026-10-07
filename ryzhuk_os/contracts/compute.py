"""Contratti provider-neutral del Compute Broker (spec 01B).

`ComputeRequest` descrive ciò che il proprietario chiede; `ComputeOffer` è una
proposta confrontabile; `ComputeLease` vincola provider, risorsa, budget,
scadenza e operazioni consentite. `RiskDecision` e `ApprovalReceipt` integrano
il motore di policy/approval esistente (`gate.Gate`, `permissions`) senza
duplicarlo: il broker restituisce un esito firmato dall'owner.

Gli stati del lease rispettano l'enum della spec 01B:
`draft, quoted, approved, provisioning, bootstrapping, ready, leased, running,
checkpointing, suspended, archived, terminated, failed,
termination_unconfirmed`. `stop`, `suspend`, `terminate` e conferma fatturazione
restano distinti.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import Enum
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, utc_now
from .work_order import RiskLevel


class ComponentStatus(str, Enum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"  # mai un falso successo (Review Focus 4)
    UNKNOWN = "unknown"


class LeaseState(str, Enum):
    DRAFT = "draft"
    QUOTED = "quoted"
    APPROVED = "approved"
    PROVISIONING = "provisioning"
    BOOTSTRAPPING = "bootstrapping"
    READY = "ready"
    LEASED = "leased"
    RUNNING = "running"
    CHECKPOINTING = "checkpointing"
    SUSPENDED = "suspended"
    ARCHIVED = "archived"
    TERMINATED = "terminated"
    FAILED = "failed"
    TERMINATION_UNCONFIRMED = "termination_unconfirmed"


_TERMINAL_LEASE = {
    LeaseState.ARCHIVED,
    LeaseState.TERMINATED,
    LeaseState.FAILED,
}

LEASE_TRANSITIONS: dict[LeaseState, frozenset[LeaseState]] = {
    LeaseState.DRAFT: frozenset({LeaseState.QUOTED, LeaseState.FAILED}),
    LeaseState.QUOTED: frozenset(
        {LeaseState.APPROVED, LeaseState.ARCHIVED, LeaseState.FAILED}
    ),
    LeaseState.APPROVED: frozenset(
        {LeaseState.PROVISIONING, LeaseState.ARCHIVED, LeaseState.FAILED}
    ),
    LeaseState.PROVISIONING: frozenset(
        {
            LeaseState.BOOTSTRAPPING,
            LeaseState.FAILED,
            LeaseState.TERMINATION_UNCONFIRMED,
        }
    ),
    LeaseState.BOOTSTRAPPING: frozenset(
        {LeaseState.READY, LeaseState.FAILED, LeaseState.TERMINATION_UNCONFIRMED}
    ),
    LeaseState.READY: frozenset(
        {LeaseState.LEASED, LeaseState.ARCHIVED, LeaseState.TERMINATION_UNCONFIRMED}
    ),
    LeaseState.LEASED: frozenset({LeaseState.RUNNING, LeaseState.SUSPENDED}),
    LeaseState.RUNNING: frozenset(
        {
            LeaseState.CHECKPOINTING,
            LeaseState.SUSPENDED,
            LeaseState.TERMINATION_UNCONFIRMED,
            LeaseState.FAILED,
        }
    ),
    LeaseState.CHECKPOINTING: frozenset(
        {LeaseState.RUNNING, LeaseState.SUSPENDED, LeaseState.FAILED}
    ),
    LeaseState.SUSPENDED: frozenset(
        {LeaseState.RUNNING, LeaseState.ARCHIVED, LeaseState.TERMINATION_UNCONFIRMED}
    ),
    LeaseState.ARCHIVED: frozenset(),
    LeaseState.TERMINATED: frozenset(),
    LeaseState.FAILED: frozenset(),
    LeaseState.TERMINATION_UNCONFIRMED: frozenset(
        {LeaseState.TERMINATED, LeaseState.FAILED}
    ),
}


def can_transition_lease(current: LeaseState, target: LeaseState) -> bool:
    return target in LEASE_TRANSITIONS[current]


def is_terminal_lease(state: LeaseState) -> bool:
    return state in _TERMINAL_LEASE


class BillingState(str, Enum):
    NOT_STARTED = "not_started"
    ESTIMATED = "estimated"
    ACCRUING = "accruing"
    FINALIZED = "finalized"  # `billing confirmed` distinto da `terminated`
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ComputeResources:
    os: str
    cpu_cores: int = 0
    ram_gb: int = 0
    gpu_model: str = ""
    vram_gb: int = 0
    disk_gb: int = 0
    region: str = ""

    def __post_init__(self):
        if not self.os.strip():
            raise ContractValidationError("resources.os must not be empty")
        for name, value in (
            ("cpu_cores", self.cpu_cores),
            ("ram_gb", self.ram_gb),
            ("vram_gb", self.vram_gb),
            ("disk_gb", self.disk_gb),
        ):
            if value < 0:
                raise ContractValidationError(f"resources.{name} must be non-negative")

    def to_dict(self) -> dict:
        return {
            "os": self.os,
            "cpuCores": self.cpu_cores,
            "ramGb": self.ram_gb,
            "gpuModel": self.gpu_model,
            "vramGb": self.vram_gb,
            "diskGb": self.disk_gb,
            "region": self.region,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ComputeResources":
        return cls(
            os=str(data.get("os", "")),
            cpu_cores=int(data.get("cpuCores", 0)),
            ram_gb=int(data.get("ramGb", 0)),
            gpu_model=str(data.get("gpuModel", "")),
            vram_gb=int(data.get("vramGb", 0)),
            disk_gb=int(data.get("diskGb", 0)),
            region=str(data.get("region", "")),
        )


@dataclass(frozen=True)
class ComputeRequest:
    id: str
    purpose: str
    owner_id: str
    resources: ComputeResources
    risk: RiskLevel
    max_cost_usd: Decimal = Decimal("0")
    duration_hours: float = 0.0
    idempotency_key: str = ""
    region: str = ""
    models: tuple[str, ...] = ()
    policy: dict = field(default_factory=dict)
    status: ComponentStatus = ComponentStatus.UNKNOWN
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "compute-request"

    def __post_init__(self):
        if not self.purpose.strip():
            raise ContractValidationError("purpose must not be empty")
        if not self.owner_id.strip():
            raise ContractValidationError("ownerId must not be empty")
        if not self.idempotency_key.strip():
            raise ContractValidationError("idempotencyKey must not be empty")
        if self.max_cost_usd < 0:
            raise ContractValidationError("maxCostUsd must be non-negative")
        if self.duration_hours < 0:
            raise ContractValidationError("durationHours must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "purpose": self.purpose,
            "ownerId": self.owner_id,
            "resources": self.resources.to_dict(),
            "risk": self.risk.value,
            "maxCostUsd": str(self.max_cost_usd),
            "durationHours": self.duration_hours,
            "idempotencyKey": self.idempotency_key,
            "region": self.region,
            "models": list(self.models),
            "policy": self.policy,
            "status": self.status.value,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ComputeRequest":
        return cls(
            id=str(data.get("id", "")),
            purpose=str(data.get("purpose", "")),
            owner_id=str(data.get("ownerId", "")),
            resources=ComputeResources.from_dict(data.get("resources", {})),
            risk=RiskLevel(str(data.get("risk", RiskLevel.LOW.value))),
            max_cost_usd=Decimal(str(data.get("maxCostUsd", "0"))),
            duration_hours=float(data.get("durationHours", 0.0)),
            idempotency_key=str(data.get("idempotencyKey", "")),
            region=str(data.get("region", "")),
            models=tuple(data.get("models", ())),
            policy=dict(data.get("policy", {})),
            status=ComponentStatus(
                str(data.get("status", ComponentStatus.UNKNOWN.value))
            ),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class ComputeOffer:
    id: str
    request_id: str
    provider: str
    resources: ComputeResources
    hourly_cost_usd: Decimal
    estimated_total_usd: Decimal
    availability: ComponentStatus = ComponentStatus.UNKNOWN
    caveats: tuple[str, ...] = ()
    quoted_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "compute-offer"

    def __post_init__(self):
        if not self.provider.strip():
            raise ContractValidationError("provider must not be empty")
        if not self.request_id.strip():
            raise ContractValidationError("requestId must not be empty")
        if self.hourly_cost_usd < 0 or self.estimated_total_usd < 0:
            raise ContractValidationError("offer costs must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "requestId": self.request_id,
            "provider": self.provider,
            "resources": self.resources.to_dict(),
            "hourlyCostUsd": str(self.hourly_cost_usd),
            "estimatedTotalUsd": str(self.estimated_total_usd),
            "availability": self.availability.value,
            "caveats": list(self.caveats),
            "quotedAt": self.quoted_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ComputeOffer":
        return cls(
            id=str(data.get("id", "")),
            request_id=str(data.get("requestId", "")),
            provider=str(data.get("provider", "")),
            resources=ComputeResources.from_dict(data.get("resources", {})),
            hourly_cost_usd=Decimal(str(data.get("hourlyCostUsd", "0"))),
            estimated_total_usd=Decimal(str(data.get("estimatedTotalUsd", "0"))),
            availability=ComponentStatus(
                str(data.get("availability", ComponentStatus.UNKNOWN.value))
            ),
            caveats=tuple(data.get("caveats", ())),
            quoted_at=str(data.get("quotedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class ComputeLease:
    id: str
    request_id: str
    offer_id: str
    provider: str
    owner_id: str
    budget_usd: Decimal
    expires_at: str
    allowed_operations: tuple[str, ...]
    state: LeaseState = LeaseState.DRAFT
    billing_state: BillingState = BillingState.NOT_STARTED
    resource_id: str = ""
    watchdog_id: str = ""
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "compute-lease"

    def __post_init__(self):
        if not self.owner_id.strip():
            raise ContractValidationError("ownerId must not be empty")
        if not self.provider.strip():
            raise ContractValidationError("provider must not be empty")
        if not self.expires_at.strip():
            raise ContractValidationError("expiresAt must not be empty")
        if self.budget_usd < 0:
            raise ContractValidationError("budgetUsd must be non-negative")

    def transition(self, target: LeaseState) -> "ComputeLease":
        if not can_transition_lease(self.state, target):
            raise ContractValidationError(
                f"forbidden lease transition: {self.state.value} -> {target.value}"
            )
        return replace(self, state=target)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "requestId": self.request_id,
            "offerId": self.offer_id,
            "provider": self.provider,
            "ownerId": self.owner_id,
            "budgetUsd": str(self.budget_usd),
            "expiresAt": self.expires_at,
            "allowedOperations": list(self.allowed_operations),
            "state": self.state.value,
            "billingState": self.billing_state.value,
            "resourceId": self.resource_id,
            "watchdogId": self.watchdog_id,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ComputeLease":
        return cls(
            id=str(data.get("id", "")),
            request_id=str(data.get("requestId", "")),
            offer_id=str(data.get("offerId", "")),
            provider=str(data.get("provider", "")),
            owner_id=str(data.get("ownerId", "")),
            budget_usd=Decimal(str(data.get("budgetUsd", "0"))),
            expires_at=str(data.get("expiresAt", "")),
            allowed_operations=tuple(data.get("allowedOperations", ())),
            state=LeaseState(str(data.get("state", LeaseState.DRAFT.value))),
            billing_state=BillingState(
                str(data.get("billingState", BillingState.NOT_STARTED.value))
            ),
            resource_id=str(data.get("resourceId", "")),
            watchdog_id=str(data.get("watchdogId", "")),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class RiskDecision:
    risk: RiskLevel
    allowed: bool
    requires_approval: bool
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "risk": self.risk.value,
            "allowed": self.allowed,
            "requiresApproval": self.requires_approval,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RiskDecision":
        return cls(
            risk=RiskLevel(str(data.get("risk", RiskLevel.LOW.value))),
            allowed=bool(data.get("allowed", False)),
            requires_approval=bool(data.get("requiresApproval", False)),
            reason=str(data.get("reason", "")),
        )


@dataclass(frozen=True)
class ApprovalReceipt:
    id: str
    subject_id: str
    owner_id: str
    approved: bool
    expires_at: str = ""
    scope: tuple[str, ...] = ()
    issued_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "approval-receipt"

    def __post_init__(self):
        if not self.owner_id.strip():
            raise ContractValidationError("ownerId must not be empty")
        if not self.subject_id.strip():
            raise ContractValidationError("subjectId must not be empty")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "subjectId": self.subject_id,
            "ownerId": self.owner_id,
            "approved": self.approved,
            "expiresAt": self.expires_at,
            "scope": list(self.scope),
            "issuedAt": self.issued_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ApprovalReceipt":
        return cls(
            id=str(data.get("id", "")),
            subject_id=str(data.get("subjectId", "")),
            owner_id=str(data.get("ownerId", "")),
            approved=bool(data.get("approved", False)),
            expires_at=str(data.get("expiresAt", "")),
            scope=tuple(data.get("scope", ())),
            issued_at=str(data.get("issuedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(ComputeRequest.CONTRACT_TYPE, "1.0", ComputeRequest)
register_contract(ComputeOffer.CONTRACT_TYPE, "1.0", ComputeOffer)
register_contract(ComputeLease.CONTRACT_TYPE, "1.0", ComputeLease)
register_contract(ApprovalReceipt.CONTRACT_TYPE, "1.0", ApprovalReceipt)
