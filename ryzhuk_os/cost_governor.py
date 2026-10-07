"""AI Cost Governor (RFC-003, T-006): stima prima, mai un secondo calcolo.

`estimate()` e' l'unico punto che decide se una chiamata a pagamento parte,
aspetta una persona o si ferma. Non calcola prezzi da solo: chiama
`pricing.rates()`/`pricing.cost()`, che restano l'unica fonte del numero.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from . import permissions, pricing
from .contracts.costs import CostEstimate


@dataclass(frozen=True)
class GovernorRequest:
    """Cio' che serve per decidere, prima che la chiamata parta."""

    provider: str
    model: str
    estimated_tokens_in: int = 800
    estimated_tokens_out: int = 400
    escalated: bool = False
    reason: str = ""
    mission_spent_usd: float = 0.0
    when: dt.datetime | None = None
    detail: str = ""


def _usage(request: GovernorRequest) -> dict:
    return {
        "tokensIn": request.estimated_tokens_in,
        "tokensOut": request.estimated_tokens_out,
    }


_ESCALATION_USAGE = {"tokensIn": 800, "tokensOut": 400}


def is_more_costly(
    old_provider: str,
    old_model: str,
    new_provider: str,
    new_model: str,
    when: dt.datetime | None = None,
) -> bool:
    """Il modello scelto costa piu' di quello attuale, a parita' di uso nominale?

    Usata per riconoscere un'escalation scelta apposta (T-008, punto aperto di
    T-006): non e' un secondo calcolo del prezzo reale di una chiamata, solo il
    confronto fra due tariffe con lo stesso uso convenzionale (800 token in,
    400 out — quello di `GovernorRequest`), tramite `pricing.cost()`.
    """
    when = when or dt.datetime.now(dt.timezone.utc)
    old_cost, _ = pricing.cost(_ESCALATION_USAGE, old_provider, old_model, when)
    new_cost, _ = pricing.cost(_ESCALATION_USAGE, new_provider, new_model, when)
    return new_cost > old_cost


def estimate(store, request: GovernorRequest) -> CostEstimate:
    """`allow`, `ask` (con voce nella Owner Inbox lasciata al chiamante) o
    `deny`, mai un blocco silenzioso: la ragione e' sempre scritta."""
    when = request.when or dt.datetime.now(dt.timezone.utc)
    usage = _usage(request)
    now_cost, _ = pricing.cost(usage, request.provider, request.model, when)
    is_paid = pricing.rates(request.provider, request.model, when) is not None

    economy_starts_at, economy_cost = pricing.next_economy_window(
        request.provider, request.model, when, usage
    )
    saving = round(max(0.0, now_cost - economy_cost), 6)

    def _deny(reason: str) -> CostEstimate:
        return CostEstimate(
            now_cost=_dec(now_cost),
            economy_window_starts_at=economy_starts_at,
            economy_window_cost=_dec(economy_cost),
            saving=_dec(saving),
            decision="deny",
            reason=reason,
        )

    def _ask(reason: str) -> CostEstimate:
        return CostEstimate(
            now_cost=_dec(now_cost),
            economy_window_starts_at=economy_starts_at,
            economy_window_cost=_dec(economy_cost),
            saving=_dec(saving),
            decision="ask",
            reason=reason,
        )

    if request.escalated and not request.reason.strip():
        return _deny("escalation verso un modello piu' costoso senza motivo")

    mode = str(permissions.setting(store, "modalita_costi") or "budget_protetto")
    if mode == "zero_budget" and is_paid:
        return _deny("zero_budget: modello a pagamento rifiutato")

    tetto_giorno = float(permissions.setting(store, "tetto_giorno") or 0)
    spent_today = float(store.spent_today())
    if tetto_giorno > 0 and spent_today >= tetto_giorno:
        return _deny(f"tetto di spesa del giorno raggiunto: {
                spent_today:.2f}$ su {
                tetto_giorno:.2f}$")

    tetto_missione = float(permissions.setting(store, "tetto_missione") or 0)
    if tetto_missione > 0 and (request.mission_spent_usd + now_cost) > tetto_missione:
        return _deny(f"tetto di spesa della missione superato: " f"{
                request.mission_spent_usd +
                now_cost:.2f}$ su {
                tetto_missione:.2f}$")

    if mode == "budget_protetto" and is_paid:
        soglia_conferma = float(
            permissions.setting(store, "soglia_conferma_costo") or 0
        )
        residuo_giorno = (tetto_giorno - spent_today) if tetto_giorno > 0 else None
        over_residuo = residuo_giorno is not None and now_cost > residuo_giorno
        over_soglia = soglia_conferma > 0 and now_cost > soglia_conferma
        if over_residuo:
            return _ask(
                f"budget_protetto: stima {now_cost:.4f}$ oltre il residuo del giorno "
                f"({residuo_giorno:.4f}$)"
            )
        if over_soglia:
            return _ask(
                f"budget_protetto: stima {now_cost:.4f}$ oltre la soglia di conferma "
                f"({soglia_conferma:.4f}$)"
            )

    return CostEstimate(
        now_cost=_dec(now_cost),
        economy_window_starts_at=economy_starts_at,
        economy_window_cost=_dec(economy_cost),
        saving=_dec(saving),
        decision="allow",
        reason="",
    )


def _dec(value: float) -> Decimal:
    return Decimal(str(round(value, 6)))
