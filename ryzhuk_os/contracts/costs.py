"""Contratti dell'AI Cost Governor (RFC-003, T-006).

Tre tipi: una riga del Pricing Calendar (`rz.data.pricing_calendar`), una riga
del registro costi append-only (`rz.data.cost_ledger_entry`) e l'esito del
Governor prima di una chiamata a pagamento (`rz.data.cost_estimate`). Nessuno
dei tre calcola un prezzo: incapsulano solo quello che `pricing.py` e
`cost_governor.py` hanno gia' calcolato.

S01 (porta unica dei costi) aggiunge la riserva prima della chiamata
(`rz.data.cost_reservation`) e il saldo dopo (`rz.data.cost_settlement`), con
lo schema in `schemas/contracts/cost-reservation.schema.json`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now

DECISIONS = ("allow", "ask", "deny")
RESULT_QUALITIES = ("good", "ok", "failed", "unknown")
# Da dove viene il numero. «pessimistico»: prezzo ignoto, stimato al rialzo e
# mai zero; «dichiarato»: il fornitore ha detto quanto e' costata la chiamata.
ESTIMATE_SOURCES = ("listino", "pessimistico", "gratuito")
COST_SOURCES = ("dichiarato", "listino", "pessimistico", "gratuito")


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
            cache_read_usd_per_million=Decimal(str(data.get("cacheReadUsdPerMillion", "0"))),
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
    # S01: la riserva da cui nasce la voce e da dove viene il numero.
    reservation_id: str = ""
    cost_source: str = ""

    CONTRACT_TYPE: ClassVar[str] = "cost-ledger-entry"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("provider", self.provider)
        require_text("model", self.model)
        if self.result_quality not in RESULT_QUALITIES:
            raise ContractValidationError("result_quality sconosciuto: " + self.result_quality)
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
            "reservationId": self.reservation_id,
            "costSource": self.cost_source,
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
            reservation_id=str(data.get("reservationId", "")),
            cost_source=str(data.get("costSource", "")),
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


def _non_negative(**values: Decimal | int) -> None:
    for name, value in values.items():
        if value < 0:
            raise ContractValidationError(f"{name} non puo' essere negativo")


@dataclass(frozen=True)
class Reservation:
    """La porta unica dei costi (S01): una chiamata riservata PRIMA di partire.

    La stima e' in USD con i prezzi di `pricing.py`, convertita in EUR con il
    cambio impostato a mano e arrotondata contro di noi. Un prezzo ignoto non
    vale zero: `estimate_source="pessimistico"` con una cifra sempre positiva.
    Una riserva `allow`/`ask` non puo' superare il tetto del mese: oltre il
    tetto la sola decisione valida e' `deny`.
    """

    id: str
    provider: str
    model: str
    estimated_cost_usd: Decimal
    estimated_cost_eur: Decimal
    month_spent_eur: Decimal
    monthly_cap_eur: Decimal
    usd_per_eur: Decimal
    decision: str
    expires_at: str
    reason: str = ""
    estimate_source: str = "listino"
    agent_id: str = ""
    purpose: str = ""
    fx_warning: str = ""
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "cost-reservation"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("provider", self.provider)
        require_text("model", self.model)
        require_text("expires_at", self.expires_at)
        if self.decision not in DECISIONS:
            raise ContractValidationError("decisione sconosciuta: " + self.decision)
        if self.decision != "allow" and not self.reason.strip():
            raise ContractValidationError("ask/deny richiedono un motivo")
        if self.estimate_source not in ESTIMATE_SOURCES:
            raise ContractValidationError(
                "origine della stima sconosciuta: " + self.estimate_source
            )
        _non_negative(
            estimated_cost_usd=self.estimated_cost_usd,
            estimated_cost_eur=self.estimated_cost_eur,
            month_spent_eur=self.month_spent_eur,
            monthly_cap_eur=self.monthly_cap_eur,
        )
        if self.usd_per_eur <= 0:
            raise ContractValidationError("il cambio dollari per euro deve essere positivo")
        if self.estimate_source == "pessimistico" and self.estimated_cost_usd <= 0:
            raise ContractValidationError("una stima pessimistica non puo' valere zero")
        over_cap = self.month_spent_eur + self.estimated_cost_eur > self.monthly_cap_eur
        if self.decision != "deny" and self.estimated_cost_eur > 0 and over_cap:
            raise ContractValidationError("riserva oltre il tetto del mese: solo deny e' valido")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "provider": self.provider,
            "model": self.model,
            "estimatedCostUsd": str(self.estimated_cost_usd),
            "estimatedCostEur": str(self.estimated_cost_eur),
            "monthSpentEur": str(self.month_spent_eur),
            "monthlyCapEur": str(self.monthly_cap_eur),
            "usdPerEur": str(self.usd_per_eur),
            "decision": self.decision,
            "reason": self.reason,
            "estimateSource": self.estimate_source,
            "agentId": self.agent_id,
            "purpose": self.purpose,
            "fxWarning": self.fx_warning,
            "createdAt": self.created_at,
            "expiresAt": self.expires_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Reservation":
        return cls(
            id=str(data.get("id", "")),
            provider=str(data.get("provider", "")),
            model=str(data.get("model", "")),
            estimated_cost_usd=Decimal(str(data.get("estimatedCostUsd", "0"))),
            estimated_cost_eur=Decimal(str(data.get("estimatedCostEur", "0"))),
            month_spent_eur=Decimal(str(data.get("monthSpentEur", "0"))),
            monthly_cap_eur=Decimal(str(data.get("monthlyCapEur", "0"))),
            usd_per_eur=Decimal(str(data.get("usdPerEur", "0"))),
            decision=str(data.get("decision", "")),
            reason=str(data.get("reason", "")),
            estimate_source=str(data.get("estimateSource", "")),
            agent_id=str(data.get("agentId", "")),
            purpose=str(data.get("purpose", "")),
            fx_warning=str(data.get("fxWarning", "")),
            created_at=str(data.get("createdAt", utc_now())),
            expires_at=str(data.get("expiresAt", "")),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class Settlement:
    """Il costo reale di una chiamata gia' riservata. Senza riserva non esiste."""

    reservation_id: str
    provider: str
    model: str
    actual_cost_usd: Decimal
    cost_source: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    ledger_entry_id: str = ""
    settled_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "cost-settlement"

    def __post_init__(self) -> None:
        require_text("reservation_id", self.reservation_id)
        require_text("provider", self.provider)
        require_text("model", self.model)
        if self.cost_source not in COST_SOURCES:
            raise ContractValidationError("origine del costo sconosciuta: " + self.cost_source)
        _non_negative(
            actual_cost_usd=self.actual_cost_usd,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            cached_tokens=self.cached_tokens,
        )
        if self.cost_source == "pessimistico" and self.actual_cost_usd <= 0:
            raise ContractValidationError("un costo pessimistico non puo' valere zero")

    def to_dict(self) -> dict:
        return {
            "reservationId": self.reservation_id,
            "provider": self.provider,
            "model": self.model,
            "actualCostUsd": str(self.actual_cost_usd),
            "costSource": self.cost_source,
            "inputTokens": self.input_tokens,
            "outputTokens": self.output_tokens,
            "cachedTokens": self.cached_tokens,
            "ledgerEntryId": self.ledger_entry_id,
            "settledAt": self.settled_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Settlement":
        return cls(
            reservation_id=str(data.get("reservationId", "")),
            provider=str(data.get("provider", "")),
            model=str(data.get("model", "")),
            actual_cost_usd=Decimal(str(data.get("actualCostUsd", "0"))),
            cost_source=str(data.get("costSource", "")),
            input_tokens=int(data.get("inputTokens", 0)),
            output_tokens=int(data.get("outputTokens", 0)),
            cached_tokens=int(data.get("cachedTokens", 0)),
            ledger_entry_id=str(data.get("ledgerEntryId", "")),
            settled_at=str(data.get("settledAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(PricingCalendarRow.CONTRACT_TYPE, "1.0", PricingCalendarRow)
register_contract(Reservation.CONTRACT_TYPE, "1.0", Reservation)
register_contract(Settlement.CONTRACT_TYPE, "1.0", Settlement)
register_contract(CostLedgerEntry.CONTRACT_TYPE, "1.0", CostLedgerEntry)
register_contract(CostEstimate.CONTRACT_TYPE, "1.0", CostEstimate)
