"""Contratti dell'AI Cost Governor (RFC-003, T-006).

Tre tipi: una riga del Pricing Calendar (`rz.data.pricing_calendar`), una riga
del registro costi append-only (`rz.data.cost_ledger_entry`) e l'esito del
Governor prima di una chiamata a pagamento (`rz.data.cost_estimate`). Nessuno
dei tre calcola un prezzo: incapsulano solo quello che `pricing.py` e
`cost_governor.py` hanno gia' calcolato.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now

DECISIONS = ("allow", "ask", "deny")
RESULT_QUALITIES = ("good", "ok", "failed", "unknown")


@dataclass(frozen=True)
class PricingCalendarRow:
    provider: str
    model: str
    input_usd_per_million: Decimal
    output_usd_per_million: Decimal
    cache_read_usd_per_million: Decimal = Decimal("0")
    off_peak_multiplier: Decimal = Decimal("1")
    verified_at: str = ""
    stale: bool = False
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "pricing-calendar"

    def __post_init__(self) -> None:
        require_text("provider", self.provider)
        require_text("model", self.model)
        if self.input_usd_per_million < 0 or self.output_usd_per_million < 0:
            raise ContractValidationError("i prezzi non possono essere negativi")

    def to_dict(self) -> dict:
        return {
            "provider": self.provider,
            "model": self.model,
            "inUsdPerMillion": str(self.input_usd_per_million),
            "outUsdPerMillion": str(self.output_usd_per_million),
            "cacheReadUsdPerMillion": str(self.cache_read_usd_per_million),
            "offPeakMultiplier": str(self.off_peak_multiplier),
            "verifiedAt": self.verified_at,
            "stale": self.stale,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PricingCalendarRow":
        return cls(
            provider=str(data.get("provider", "")),
            model=str(data.get("model", "")),
            input_usd_per_million=Decimal(str(data.get("inUsdPerMillion", "0"))),
            output_usd_per_million=Decimal(str(data.get("outUsdPerMillion", "0"))),
            cache_read_usd_per_million=Decimal(
                str(data.get("cacheReadUsdPerMillion", "0"))
            ),
            off_peak_multiplier=Decimal(str(data.get("offPeakMultiplier", "1"))),
            verified_at=str(data.get("verifiedAt", "")),
            stale=bool(data.get("stale", False)),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class CostLedgerEntry:
    id: str
    provider: str
    model: str
    role: str = ""
    task_id: str = ""
    behavior_profile: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    price_window: str = ""
    estimated_cost: Decimal = Decimal("0")
    actual_cost: Decimal = Decimal("0")
    currency: str = "USD"
    result_quality: str = "unknown"
    escalated: bool = False
    reason: str = ""
    event_id: str = ""
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "cost-ledger-entry"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("provider", self.provider)
        require_text("model", self.model)
        if self.result_quality not in RESULT_QUALITIES:
            raise ContractValidationError(
                "result_quality sconosciuto: " + self.result_quality
            )
        if self.actual_cost < 0 or self.estimated_cost < 0:
            raise ContractValidationError("i costi non possono essere negativi")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "provider": self.provider,
            "model": self.model,
            "role": self.role,
            "taskId": self.task_id,
            "behaviorProfile": self.behavior_profile,
            "inputTokens": self.input_tokens,
            "outputTokens": self.output_tokens,
            "cachedTokens": self.cached_tokens,
            "priceWindow": self.price_window,
            "estimatedCost": str(self.estimated_cost),
            "actualCost": str(self.actual_cost),
            "currency": self.currency,
            "resultQuality": self.result_quality,
            "escalated": self.escalated,
            "reason": self.reason,
            "eventId": self.event_id,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CostLedgerEntry":
        return cls(
            id=str(data.get("id", "")),
            provider=str(data.get("provider", "")),
            model=str(data.get("model", "")),
            role=str(data.get("role", "")),
            task_id=str(data.get("taskId", "")),
            behavior_profile=str(data.get("behaviorProfile", "")),
            input_tokens=int(data.get("inputTokens", 0)),
            output_tokens=int(data.get("outputTokens", 0)),
            cached_tokens=int(data.get("cachedTokens", 0)),
            price_window=str(data.get("priceWindow", "")),
            estimated_cost=Decimal(str(data.get("estimatedCost", "0"))),
            actual_cost=Decimal(str(data.get("actualCost", "0"))),
            currency=str(data.get("currency", "USD")),
            result_quality=str(data.get("resultQuality", "unknown")),
            escalated=bool(data.get("escalated", False)),
            reason=str(data.get("reason", "")),
            event_id=str(data.get("eventId", "")),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class CostEstimate:
    now_cost: Decimal
    economy_window_starts_at: str
    economy_window_cost: Decimal
    saving: Decimal
    decision: str
    reason: str = ""
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "cost-estimate"

    def __post_init__(self) -> None:
        if self.decision not in DECISIONS:
            raise ContractValidationError("decisione sconosciuta: " + self.decision)
        if self.decision != "allow" and not self.reason.strip():
            raise ContractValidationError("ask/deny richiedono un motivo")

    def to_dict(self) -> dict:
        return {
            "now": str(self.now_cost),
            "economyWindow": {
                "startsAt": self.economy_window_starts_at,
                "costUsd": str(self.economy_window_cost),
            },
            "saving": str(self.saving),
            "decision": self.decision,
            "reason": self.reason,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CostEstimate":
        window = data.get("economyWindow") or {}
        return cls(
            now_cost=Decimal(str(data.get("now", "0"))),
            economy_window_starts_at=str(window.get("startsAt", "")),
            economy_window_cost=Decimal(str(window.get("costUsd", "0"))),
            saving=Decimal(str(data.get("saving", "0"))),
            decision=str(data.get("decision", "allow")),
            reason=str(data.get("reason", "")),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(PricingCalendarRow.CONTRACT_TYPE, "1.0", PricingCalendarRow)
register_contract(CostLedgerEntry.CONTRACT_TYPE, "1.0", CostLedgerEntry)
register_contract(CostEstimate.CONTRACT_TYPE, "1.0", CostEstimate)
