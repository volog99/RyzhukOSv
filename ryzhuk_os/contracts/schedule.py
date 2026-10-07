"""Contratti dei lavori AI programmati nelle fasce economiche (RFC-004, T-007).

Due tipi: lo stato completo di un lavoro `economy` (`rz.data.scheduled_job`) e
l'evento emesso quando il ricalcolo prima della partenza lo sposta a un'altra
finestra (`rz.event.scheduled_job_rescheduled`). Nessuno dei due calcola un
prezzo: incapsulano solo quello che `pricing.py` e `cost_governor.py` hanno
gia' calcolato, come i contratti dell'AI Cost Governor (RFC-003).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now

PRIORITIES = ("low", "normal", "high", "urgent")
JOB_STATES = (
    "draft",
    "priced",
    "scheduled_economy_window",
    "waiting_confirmation",
    "ready_to_run",
    "running",
    "completed",
    "failed",
    "cancelled",
    "rescheduled",
)


@dataclass(frozen=True)
class ScheduledJob:
    id: str
    priority: str = "normal"
    deadline_utc: str = ""
    provider: str = ""
    model: str = ""
    max_estimated_cost: Decimal = Decimal("0")
    estimated_cost_now: Decimal = Decimal("0")
    estimated_cost_scheduled: Decimal = Decimal("0")
    estimated_savings: Decimal = Decimal("0")
    requires_confirmation: bool = False
    user_timezone: str = "Europe/Rome"
    provider_timezone: str = "UTC"
    status: str = "draft"
    next_run_utc: str = ""
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "scheduled-job"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        if self.priority not in PRIORITIES:
            raise ContractValidationError("priorita' sconosciuta: " + self.priority)
        if self.status not in JOB_STATES:
            raise ContractValidationError("stato sconosciuto: " + self.status)
        if self.max_estimated_cost < 0:
            raise ContractValidationError("max_estimated_cost non puo' essere negativo")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "priority": self.priority,
            "deadlineUtc": self.deadline_utc,
            "provider": self.provider,
            "model": self.model,
            "maxEstimatedCost": str(self.max_estimated_cost),
            "estimatedCostNow": str(self.estimated_cost_now),
            "estimatedCostScheduled": str(self.estimated_cost_scheduled),
            "estimatedSavings": str(self.estimated_savings),
            "requiresConfirmation": self.requires_confirmation,
            "userTimezone": self.user_timezone,
            "providerTimezone": self.provider_timezone,
            "status": self.status,
            "nextRunUtc": self.next_run_utc,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ScheduledJob":
        return cls(
            id=str(data.get("id", "")),
            priority=str(data.get("priority", "normal")),
            deadline_utc=str(data.get("deadlineUtc", "")),
            provider=str(data.get("provider", "")),
            model=str(data.get("model", "")),
            max_estimated_cost=Decimal(str(data.get("maxEstimatedCost", "0"))),
            estimated_cost_now=Decimal(str(data.get("estimatedCostNow", "0"))),
            estimated_cost_scheduled=Decimal(
                str(data.get("estimatedCostScheduled", "0"))
            ),
            estimated_savings=Decimal(str(data.get("estimatedSavings", "0"))),
            requires_confirmation=bool(data.get("requiresConfirmation", False)),
            user_timezone=str(data.get("userTimezone", "Europe/Rome")),
            provider_timezone=str(data.get("providerTimezone", "UTC")),
            status=str(data.get("status", "draft")),
            next_run_utc=str(data.get("nextRunUtc", "")),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class ScheduledJobRescheduled:
    id: str
    previous_next_run_utc: str
    new_next_run_utc: str
    reason: str
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "scheduled-job-rescheduled"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("reason", self.reason)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "previousNextRunUtc": self.previous_next_run_utc,
            "newNextRunUtc": self.new_next_run_utc,
            "reason": self.reason,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ScheduledJobRescheduled":
        return cls(
            id=str(data.get("id", "")),
            previous_next_run_utc=str(data.get("previousNextRunUtc", "")),
            new_next_run_utc=str(data.get("newNextRunUtc", "")),
            reason=str(data.get("reason", "")),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(ScheduledJob.CONTRACT_TYPE, "1.0", ScheduledJob)
register_contract(ScheduledJobRescheduled.CONTRACT_TYPE, "1.0", ScheduledJobRescheduled)
