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
from urllib.parse import urlsplit

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.work_order import DataClassification, RiskLevel
from ryzhuk_os.model_gateway import (
    CAPABILITY_ALIASES,
    CatalogEntry,
    Gateway,
    ProviderKind,
)


class FreePolicy(str, Enum):
    FREE_ONLY = "free_only"
    PREFER_FREE = "prefer_free"
    PAID_ONLY = "paid_only"
    SPECIFIC_FREE = "specific_free"
    FREE_ROUTER_LOW_RISK = "free_router_low_risk"


class CostMode(str, Enum):
    """Modalita' costi (T-011a, `rz.data.cost_mode` 1.0): l'effetto e' in `route()`.

    `zero_budget` ammette solo modelli gratuiti (locali o meno); nessuno a
    pagamento parte mai. `budget_protetto` (predefinita) prova prima i modelli
    locali, poi ammette il resto entro il tetto gia' esistente. `premium` non
    aggiunge nessuna preferenza: il comportamento resta quello di prima.
    """

    ZERO_BUDGET = "zero_budget"
    BUDGET_PROTETTO = "budget_protetto"
    PREMIUM = "premium"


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
    cost_mode: CostMode = CostMode.BUDGET_PROTETTO
    purpose: str = ""
    context_required: int = 0

    def __post_init__(self):
        if self.alias not in CAPABILITY_ALIASES:
            raise ContractValidationError("unknown capability alias: " + self.alias)
        if not self.role.strip():
            raise ContractValidationError("role must not be empty")
        if self.require_diverse_provider and not self.author_provider.strip():
            raise ContractValidationError("provider diversity needs an author provider")
        for name in ("max_price_per_1k", "budget_usd"):
            amount = getattr(self, name)
            if amount is not None and (not Decimal(str(amount)).is_finite() or amount < 0):
                raise ContractValidationError(f"{name} must be finite and non-negative")
        if self.context_required < 0:
            raise ContractValidationError("context_required must be non-negative")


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
    warning: str = ""


def route(
    request: RouteRequest,
    gateway: Gateway | None = None,
    ready: tuple[str, ...] | None = None,
) -> RoutingDecision:
    """Sceglie il modello rispettando policy, budget, ordine economico e diversita."""
    gateway = gateway if gateway is not None else Gateway(environ={})
    ready_set = set(ready) if ready is not None else set(gateway.available_providers())

    private = request.data_classification in {
        DataClassification.CONFIDENTIAL, DataClassification.RESTRICTED,
    }

    def is_local(entry: CatalogEntry) -> bool:
        try:
            provider = gateway.provider(entry.provider)
            if provider.kind is not ProviderKind.LOCAL:
                return False
            endpoint = urlsplit(provider.endpoint)
            return endpoint.scheme in {"http", "https"} and endpoint.hostname in {
                "127.0.0.1", "::1", "localhost",
            }
        except (ContractValidationError, ValueError):
            return False

    def allowed(entry: CatalogEntry) -> bool:
        if entry.provider not in ready_set:
            return False
        if entry.context_window < request.context_required:
            return False
        if private and not (is_local(entry) and gateway.offline_verified(entry.provider)):
            return False
        if request.zdr_required and not entry.zdr:
            return False
        if request.purpose == "final_setting" and not is_local(entry):
            # Il proprietario decide il comportamento finale: nessun modello a
            # pagamento puo' deciderlo al suo posto
            # (paid_api_can_decide_final_behavior=false).
            return False
        if request.cost_mode is CostMode.ZERO_BUDGET and not entry.free:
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
            if (
                policy is FreePolicy.FREE_ROUTER_LOW_RISK
                and request.risk is not RiskLevel.LOW
            ):
                return False
        if (
            request.max_price_per_1k is not None
            and price_per_1k(entry) > request.max_price_per_1k
        ):
            return False
        if request.budget_usd is not None and price_per_1k(entry) > request.budget_usd:
            return False
        return True

    def local_rank(entry: CatalogEntry) -> int:
        # In `premium` nessuna preferenza per il locale: il comportamento resta
        # quello di prima (criterio 4, regressione). Nelle altre modalita' un
        # modello locale vince a parita' di fascia (criterio 3).
        if request.cost_mode is CostMode.PREMIUM:
            return 0
        return 0 if is_local(entry) else 1

    ranked = list(gateway.candidates(request.alias))
    if not ranked:
        raise ContractValidationError("no candidate for alias " + request.alias)
    allowed_entries = [entry for entry in ranked if allowed(entry)]
    ordered = sorted(
        allowed_entries,
        key=lambda entry: (TIER_RANK[entry.cost_tier], local_rank(entry)),
    )
    if not ordered:
        if private:
            raise ContractValidationError("no verified offline model satisfies the private request; no remote fallback")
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
        warning=chosen.warning,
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
