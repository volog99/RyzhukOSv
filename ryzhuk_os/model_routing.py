"""Il routing qualita/costo: sceglie il modello per ruolo, rischio, budget e policy.

La sezione 9.4 elenca i criteri di punteggio; qui si applica un ordine economico
esplicito (economico -> standard -> premium, con i gratuiti prima quando ammessi)
e si rispettano le policy sui modelli gratuiti della sezione 9.6. Nessuna spesa
silenziosa: un tetto di prezzo o di budget esclude il candidato, e il fallback
da gratuito a pagamento non avviene senza budget autorizzato.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.work_order import DataClassification, RiskLevel
from ryzhuk_os.model_gateway import CAPABILITY_ALIASES, CatalogEntry, Gateway


class FreePolicy(str, Enum):
    FREE_ONLY = "free_only"
    PREFER_FREE = "prefer_free"
    PAID_ONLY = "paid_only"
    SPECIFIC_FREE = "specific_free"
    FREE_ROUTER_LOW_RISK = "free_router_low_risk"


TIER_RANK = {"free": 0, "economy": 1, "standard": 2, "premium": 3}

TIER_NOMINAL_PRICE_PER_1K = {
    "free": Decimal("0"),
    "economy": Decimal("0.10"),
    "standard": Decimal("1.00"),
    "premium": Decimal("5.00"),
}


def price_per_1k(entry: CatalogEntry) -> Decimal:
    """Prezzo nominale per fascia, in attesa dei prezzi osservati dal pricing."""
    if entry.free:
        return Decimal("0")
    return TIER_NOMINAL_PRICE_PER_1K[entry.cost_tier]


@dataclass(frozen=True)
class RouteRequest:
    alias: str
    role: str
    risk: RiskLevel = RiskLevel.LOW
    data_classification: DataClassification = DataClassification.INTERNAL
    zdr_required: bool = False
    free_policy: FreePolicy = FreePolicy.PREFER_FREE
    specific_free: tuple[str, ...] = ()
    author_provider: str = ""
    require_diverse_provider: bool = False
    max_price_per_1k: Decimal | None = None
    budget_usd: Decimal | None = None

    def __post_init__(self):
        if self.alias not in CAPABILITY_ALIASES:
            raise ContractValidationError("unknown capability alias: " + self.alias)
        if not self.role.strip():
            raise ContractValidationError("role must not be empty")
        if self.require_diverse_provider and not self.author_provider.strip():
            raise ContractValidationError("provider diversity needs an author provider")
        if self.max_price_per_1k is not None and self.max_price_per_1k < 0:
            raise ContractValidationError("max_price_per_1k must be non-negative")
        if self.budget_usd is not None and self.budget_usd < 0:
            raise ContractValidationError("budget_usd must be non-negative")


@dataclass(frozen=True)
class RoutingDecision:
    chosen_id: str
    provider: str
    commercial_name: str
    cost_tier: str
    free: bool
    diverse_provider: bool
    reason: str
    alternatives: tuple[str, ...]


def route(
    request: RouteRequest,
    gateway: Gateway | None = None,
    ready: tuple[str, ...] | None = None,
) -> RoutingDecision:
    """Sceglie il modello rispettando policy, budget, ordine economico e diversita."""
    gateway = gateway if gateway is not None else Gateway(environ={})
    ready_set = set(ready) if ready is not None else set(gateway.ready_providers())

    def allowed(entry: CatalogEntry) -> bool:
        if entry.provider not in ready_set:
            return False
        if request.zdr_required and not entry.zdr:
            return False
        policy = request.free_policy
        if policy is FreePolicy.FREE_ONLY and not entry.free:
            return False
        if policy is FreePolicy.PAID_ONLY and entry.free:
            return False
        if policy is FreePolicy.SPECIFIC_FREE:
            if not entry.free or entry.model_id not in request.specific_free:
                return False
        if entry.model_id == "openrouter/free":
            if policy is FreePolicy.FREE_ROUTER_LOW_RISK and request.risk is not RiskLevel.LOW:
                return False
        if request.max_price_per_1k is not None and price_per_1k(entry) > request.max_price_per_1k:
            return False
        if request.budget_usd is not None and price_per_1k(entry) > request.budget_usd:
            return False
        return True

    ranked = list(gateway.candidates(request.alias))
    if not ranked:
        raise ContractValidationError("no candidate for alias " + request.alias)
    allowed_entries = [entry for entry in ranked if allowed(entry)]
    ordered = sorted(allowed_entries, key=lambda entry: TIER_RANK[entry.cost_tier])
    if not ordered:
        if request.zdr_required:
            raise ContractValidationError(
                "ZDR required but no conformant endpoint for alias "
                + request.alias
                + " (refusing to degrade privacy)"
            )
        raise ContractValidationError(
            "no model satisfies the request for alias "
            + request.alias
            + " (policy "
            + request.free_policy.value
            + ")"
        )

    chosen = ordered[0]
    diverse = False
    if request.require_diverse_provider and chosen.provider == request.author_provider:
        for candidate in ordered[1:]:
            if candidate.provider != request.author_provider:
                chosen = candidate
                diverse = True
                break
        else:
            raise ContractValidationError(
                "no candidate from a provider different from " + request.author_provider
            )
    elif request.require_diverse_provider:
        diverse = True

    reasons = [
        "alias " + request.alias,
        "fascia " + chosen.cost_tier + (" gratuita" if chosen.free else " a pagamento"),
        "policy " + request.free_policy.value,
        "rischio " + request.risk.value,
    ]
    if diverse:
        reasons.append("provider diverso dall autore " + request.author_provider)
    return RoutingDecision(
        chosen_id=chosen.model_id,
        provider=chosen.provider,
        commercial_name=chosen.commercial_name,
        cost_tier=chosen.cost_tier,
        free=chosen.free,
        diverse_provider=diverse,
        reason="; ".join(reasons),
        alternatives=tuple(
            entry.model_id for entry in ordered if entry.model_id != chosen.model_id
        ),
    )


def route_review(
    author_provider: str,
    gateway: Gateway | None = None,
    ready: tuple[str, ...] | None = None,
) -> RoutingDecision:
    """Il reviewer indipendente usa un provider diverso dall'autore (criterio 24).

    Per decisioni ad alto rischio il verifier deve usare una famiglia o un
    provider diverso: questa scorciatoia instrada l'alias `independent-review`
    richiedendo esplicitamente la diversita' del provider.
    """
    return route(
        RouteRequest(
            alias="independent-review",
            role="Independent Verifier",
            author_provider=author_provider,
            require_diverse_provider=True,
            free_policy=FreePolicy.PAID_ONLY,
        ),
        gateway=gateway,
        ready=ready,
    )
