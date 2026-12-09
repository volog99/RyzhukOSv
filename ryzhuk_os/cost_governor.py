"""AI Cost Governor (RFC-003, T-006): stima prima, mai un secondo calcolo.

`estimate()` e' l'unico punto che decide se una chiamata a pagamento parte,
aspetta una persona o si ferma. Non calcola prezzi da solo: chiama
`pricing.rates()`/`pricing.cost()`, che restano l'unica fonte del numero.

S01, porta unica dei costi: `guard()` riserva la spesa stimata PRIMA della
chiamata e la confronta con il tetto del mese in euro; `settle()` chiude la
riserva DOPO, con il costo vero, e scrive l'unica voce di costo nel registro
firmato (`ledger.py`). Un prezzo sconosciuto non vale mai zero: si usa la
tariffa piu' alta del listino (stima pessimistica).
"""

from __future__ import annotations

import datetime as dt
import ipaddress
import threading
import time
import uuid
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from urllib.parse import urlsplit

from . import permissions, pricing
from .contracts.costs import CostEstimate, CostLedgerEntry, Reservation, Settlement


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
    base_url: str = ""  # solo per `custom`: un indirizzo locale non costa
    # S02: un tetto di spesa dichiarato dal chiamante (motori esterni), in
    # dollari. None = si stima dai token; 0 = gratuito; > 0 = la stima e'
    # tutto il tetto, con origine pessimistica (zero_budget la nega).
    budget_usd: float | None = None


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
        return _deny(
            f"tetto di spesa del giorno raggiunto: {spent_today:.2f}$ su {tetto_giorno:.2f}$"
        )

    tetto_missione = float(permissions.setting(store, "tetto_missione") or 0)
    if tetto_missione > 0 and (request.mission_spent_usd + now_cost) > tetto_missione:
        return _deny(
            f"tetto di spesa della missione superato: "
            f"{request.mission_spent_usd + now_cost:.2f}$ su {tetto_missione:.2f}$"
        )

    if mode == "budget_protetto" and is_paid:
        soglia_conferma = float(permissions.setting(store, "soglia_conferma_costo") or 0)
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


# ------------------------------------------------ S01: porta unica dei costi
#
# Idea da litellm/litellm/proxy/hooks/model_max_budget_limiter.py (@670d582):
# il tetto si controlla PRIMA della chiamata, sommando la spesa gia' fatta nel
# periodo. Qui in piu' contano anche le riserve aperte, cosi' due chiamate in
# parallelo non passano entrambe sotto un tetto che insieme superano.
#
# Idea da pydantic-ai/pydantic_ai_slim/pydantic_ai/usage.py:194-198 (@3fe2194):
# un valore assente resta «non noto», distinto da zero. Qui un prezzo o un uso
# sconosciuti diventano una stima pessimistica, mai una chiamata gratis.

FREE_PROVIDERS = frozenset({"ollama"})
# Una riserva aperta pesa sul tetto finche' non e' chiusa e si puo' chiudere
# per un giorno: un lavoro a piu' giri non la perde dopo pochi minuti.
RESERVATION_TTL_S = 24 * 3600
_SETTLE_WINDOW_S = RESERVATION_TTL_S
FX_STALE_DAYS = 30
_CAP_DEFAULT = 10.0
_FX_DEFAULT = 1.0
_NOMINAL_USAGE = {"tokensIn": 800, "tokensOut": 400}
_SIX = Decimal("0.000001")

# id della riserva -> (store, riserva, agente minimo, istante di emissione)
_OPEN: dict[str, tuple] = {}
_OPEN_LOCK = threading.Lock()
# id dell'archivio -> lucchetto che tiene insieme lettura della spesa,
# controllo del tetto e inserimento della riserva (mai due `guard` a meta').
_GUARD_LOCKS: dict[int, threading.Lock] = {}


class CostGateError(ValueError):
    """Una riserva chiusa due volte, mai emessa o negata: il saldo non si scrive."""


def _number(value) -> float:
    """Un numero dall'uso del fornitore; vuoto, assente o illeggibile vale 0."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if number == number and number > 0 else 0.0  # niente NaN


def _ceil6(value) -> Decimal:
    """Arrotonda in su a sei decimali: il conto si fa sempre a nostro sfavore."""
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return Decimal("0")
    if not amount.is_finite():
        return Decimal("0")
    return max(Decimal("0"), amount.quantize(_SIX, rounding=ROUND_CEILING))


def monthly_cap_eur(store) -> float:
    """Il tetto del mese in euro: 10 se vuoto o illeggibile, 0 se negativo."""
    cap = permissions.setting(store, "governor.monthly_cap_eur")
    try:
        cap = float(cap)
    except (TypeError, ValueError):
        return _CAP_DEFAULT
    if cap != cap:
        return _CAP_DEFAULT
    return cap if cap > 0 else 0.0


def usd_per_eur(store) -> float:
    """Dollari per un euro: 1,0 (prudente) se vuoto, illeggibile o non positivo."""
    rate = permissions.setting(store, "governor.usd_per_eur")
    try:
        rate = float(rate)
    except (TypeError, ValueError):
        return _FX_DEFAULT
    return rate if rate == rate and 0 < rate < float("inf") else _FX_DEFAULT


def fx_warning(store, now: dt.datetime | None = None) -> str:
    """Un avviso se il cambio non e' mai stato scritto o ha piu' di 30 giorni."""
    updated = store.setting_updated_at("governor.usd_per_eur")
    if updated is None:
        return (
            "il cambio dollari per euro non e' mai stato impostato: uso 1,0,"
            " che conta la spesa per eccesso"
        )
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        now = now.astimezone()
    if now.timestamp() - float(updated) > FX_STALE_DAYS * 86400:
        return (
            f"il cambio dollari per euro e' fermo da piu' di {FX_STALE_DAYS} giorni:"
            " aggiornalo nelle impostazioni"
        )
    return ""


def is_local_url(url: str | None) -> bool:
    """Un indirizzo su questa macchina o in rete privata, scritto per esteso.

    Solo `localhost` o un IP letterale (loopback, privato, link-local): nessuna
    risoluzione DNS, quindi un nome pubblico non passa per locale.
    """
    try:
        host = urlsplit((url or "").strip()).hostname or ""
    except ValueError:
        return False
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def is_free(provider: str, model: str, base_url: str | None = "") -> bool:
    """Un modello locale o dichiarato gratuito: nessuna spesa, nessun tetto.

    Un servizio `custom` (LM Studio, llama.cpp...) e' gratuito solo se il suo
    indirizzo e' locale; gli altri servizi non si giudicano dall'indirizzo.

    Limite dichiarato (S02, provato in `tests/test_cost_governor.py`): un
    `custom` locale che fa da proxy verso un servizio a pagamento (LiteLLM,
    un gateway tuo) conta zero, perche' da qui non si vede cosa c'e' dietro.
    Quella spesa resta fuori dal tetto del mese: per farla contare, registra
    il servizio col suo provider vero invece che come `custom` locale.
    """
    model = (model or "").strip()
    provider = (provider or "").strip()
    return (
        provider in FREE_PROVIDERS
        or (provider == "custom" and is_local_url(base_url))
        or model.endswith(":free")
        or model == "openrouter/free"
    )


def _rate(row, key: str, factor=1.0) -> float:
    """Una tariffa positiva e finita, altrimenti 0 (OpenRouter usa -1 per «variabile»)."""
    try:
        value = float(row.get(key)) * max(1.0, float(factor or 1.0))
    except (AttributeError, TypeError, ValueError):
        return 0.0
    return value if 0 < value < float("inf") else 0.0


def _pessimistic_rates() -> dict:
    """La tariffa piu' alta che conosciamo, entrata e uscita prese separatamente.

    Guarda il listino nel codice e il calendario prezzi: un modello ignoto non
    costa meno del piu' caro di quelli che usiamo. Il catalogo OpenRouter
    scaricato resta fuori: i suoi estremi (centinaia di modelli di nicchia)
    esaurirebbero il tetto in pochi turni senza spesa vera.
    """
    rows = [row for models in pricing.TABLE.values() for row in models.values()]
    calendar = pricing.load_calendar() or {}
    rows += [
        {
            "in": _rate(row, "in", row.get("offPeakMultiplier")),
            "out": _rate(row, "out", row.get("offPeakMultiplier")),
        }
        for row in calendar.get("rows") or []
        if isinstance(row, dict)
    ]
    return {
        "in": max(_rate(row, "in") for row in rows),
        "out": max(_rate(row, "out") for row in rows),
    }


def pessimistic_cost_usd(usage: dict | None) -> float:
    """Dollari per quell'uso alla tariffa piu' alta: mai zero, nemmeno a uso vuoto."""
    usage = usage or {}
    tokens_in = _number(usage.get("tokensIn")) or _NOMINAL_USAGE["tokensIn"]
    tokens_out = _number(usage.get("tokensOut")) or _NOMINAL_USAGE["tokensOut"]
    rates = _pessimistic_rates()
    return round((tokens_in * rates["in"] + tokens_out * rates["out"]) / 1_000_000, 6)


def _open_usd(store, now: float) -> float:
    """Dollari riservati e non ancora chiusi; le voci scadute si tolgono qui."""
    with _OPEN_LOCK:
        for key in [key for key, entry in _OPEN.items() if now - entry[3] > RESERVATION_TTL_S]:
            del _OPEN[key]
        return sum(
            float(entry[1].estimated_cost_usd) for entry in _OPEN.values() if entry[0] is store
        )


def _guard_lock(store) -> threading.Lock:
    with _OPEN_LOCK:
        return _GUARD_LOCKS.setdefault(id(store), threading.Lock())


def _agent_card(agent: dict | None) -> dict | None:
    """Solo id, nome, servizio e modello: la credenziale non esce da qui."""
    if not agent:
        return None
    return {key: str(agent.get(key) or "") for key in ("id", "name", "provider", "model")}


def _log_decision(store, reservation: Reservation, agent: dict | None) -> None:
    """Una riga per ogni ask o deny: identificativi e importi, mai testo della chiamata."""
    detail = (
        f"riserva {reservation.id}: {reservation.provider}/{reservation.model},"
        f" stima {reservation.estimated_cost_eur} EUR, mese {reservation.month_spent_eur}"
        f" su {reservation.monthly_cap_eur} EUR"
    )
    store.ledger.write(
        "costo: riserva",
        reservation.decision,
        actor="agente" if agent else "sistema",
        agent=_agent_card(agent),
        detail=detail,
        why=reservation.reason,
    )


def _source_and_estimate(request: GovernorRequest, when: dt.datetime) -> tuple[str, float]:
    if request.budget_usd is not None:
        budget = min(_number(request.budget_usd), 1e9)  # infinito: supera ogni tetto
        return ("pessimistico", budget) if budget > 0 else ("gratuito", 0.0)
    if is_free(request.provider, request.model, request.base_url):
        return "gratuito", 0.0
    usage = _usage(request)
    if pricing.rates(request.provider, request.model, when) is not None:
        return "listino", pricing.cost(usage, request.provider, request.model, when)[0]
    return "pessimistico", pessimistic_cost_usd(usage)


def guard(
    store, request: GovernorRequest, *, agent: dict | None = None, purpose: str = ""
) -> Reservation:
    """La porta unica: riserva la spesa stimata prima della chiamata.

    `allow` lascia la riserva aperta (pesa sul tetto finche' `settle()` o
    `release()` non la chiudono, al massimo un giorno); `ask` e `deny` non
    riservano nulla e lasciano una riga nel registro firmato. Lettura della
    spesa, controllo e riserva stanno sotto un solo lucchetto per archivio:
    due chiamate in parallelo vicine al tetto non passano tutte e due. Le regole di
    `estimate()` (escalation, zero_budget, tetti del giorno e della missione,
    soglia di conferma) restano tutte valide: il tetto del mese si aggiunge.
    """
    with _guard_lock(store):
        reservation = _decide(store, request, agent, purpose)
    if reservation.decision != "allow":
        _log_decision(store, reservation, agent)
    return reservation


def _decide(store, request: GovernorRequest, agent: dict | None, purpose: str) -> Reservation:
    """Spesa del mese, controllo e riserva: si chiama solo col lucchetto dell'archivio."""
    when = request.when or dt.datetime.now(dt.timezone.utc)
    now = time.time()
    source, estimate_usd = _source_and_estimate(request, when)
    fx = Decimal(str(usd_per_eur(store)))
    month_usd = float(store.spent_month(when)) + _open_usd(store, now)
    month_eur = _ceil6(Decimal(str(month_usd)) / fx)
    estimate_eur = _ceil6(Decimal(str(estimate_usd)) / fx)
    cap_eur = _ceil6(monthly_cap_eur(store))

    base = estimate(store, request)
    decision, reason = base.decision, base.reason
    mode = str(permissions.setting(store, "modalita_costi") or "budget_protetto")
    if decision != "deny" and source == "pessimistico" and mode == "zero_budget":
        decision = "deny"
        reason = "zero_budget: prezzo sconosciuto, la chiamata potrebbe essere a pagamento"
    if decision != "deny" and estimate_eur > 0 and month_eur + estimate_eur > cap_eur:
        decision = "deny"
        reason = (
            f"tetto del mese raggiunto: {month_eur:.2f} EUR spesi o riservati,"
            f" questa chiamata ne stima {estimate_eur:.4f}, il tetto e' {cap_eur:.2f} EUR"
        )

    created = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    expires = created + dt.timedelta(seconds=RESERVATION_TTL_S)
    reservation = Reservation(
        id="ris-" + uuid.uuid4().hex[:16],
        provider=request.provider or "sconosciuto",
        model=request.model or "sconosciuto",
        estimated_cost_usd=_ceil6(estimate_usd),
        estimated_cost_eur=estimate_eur,
        month_spent_eur=month_eur,
        monthly_cap_eur=cap_eur,
        usd_per_eur=fx,
        decision=decision,
        reason=reason,
        estimate_source=source,
        agent_id=str((agent or {}).get("id") or ""),
        purpose=purpose,
        fx_warning=fx_warning(store, now=when),
        created_at=created.isoformat().replace("+00:00", "Z"),
        expires_at=expires.isoformat().replace("+00:00", "Z"),
    )
    if decision == "allow":
        with _OPEN_LOCK:
            _OPEN[reservation.id] = (store, reservation, _agent_card(agent), now)
    return reservation


def release(reservation: Reservation) -> None:
    """Chiude una riserva senza spesa (la chiamata non e' partita)."""
    with _OPEN_LOCK:
        _OPEN.pop(reservation.id, None)


def forget_reservations(store) -> None:
    """Toglie tutte le riserve aperte di quell'archivio (fine prova, chiusura)."""
    with _OPEN_LOCK:
        for key in [key for key, entry in _OPEN.items() if entry[0] is store]:
            del _OPEN[key]


def _actual_cost(reservation: Reservation, usage: dict) -> tuple[float, str]:
    declared = _number(usage.get("costUsd"))
    if declared > 0 or (usage.get("costDeclared") is True and "costUsd" in usage):
        # `costDeclared` (S02): chi chiama dice che anche uno zero e' dichiarato
        # (un motore esterno finito senza spesa), non un uso mancante.
        return declared, "dichiarato"
    if reservation.estimate_source == "gratuito":
        return 0.0, "gratuito"
    tokens = _number(usage.get("tokensIn")) + _number(usage.get("tokensOut"))
    estimated = float(reservation.estimated_cost_usd)
    if tokens <= 0:
        # Nessun uso dichiarato su un modello a pagamento: vale la stima, mai zero.
        return estimated or pessimistic_cost_usd({}), "pessimistico"
    clean = {
        key: int(_number(usage.get(key)))
        for key in ("tokensIn", "tokensOut", "cacheRead", "cacheWrite")
    }
    if pricing.rates(reservation.provider, reservation.model) is not None:
        return pricing.cost(clean, reservation.provider, reservation.model)[0], "listino"
    return max(estimated, pessimistic_cost_usd(clean)), "pessimistico"


def preview_cost(reservation: Reservation, usage: dict | None) -> float:
    """La cifra che `settle` scriverebbe con quell'uso, senza chiudere niente.

    Serve a chi deve mettere la spesa dentro la voce stessa (l'audit del
    profilo comportamento dell'hub) prima di saldarla.
    """
    return float(_ceil6(_actual_cost(reservation, usage if isinstance(usage, dict) else {})[0]))


def _text(details: dict, key: str, limit: int = 4000) -> str:
    value = details.get(key)
    return str(value)[:limit] if isinstance(value, (str, int, float)) else ""


def settle(
    reservation: Reservation,
    usage: dict | None,
    *,
    entry_id: str = "",
    details: dict | None = None,
) -> Settlement:
    """Chiude la riserva con il costo vero e scrive l'unica voce di costo.

    Solo una riserva emessa da `guard()`, ancora aperta, si puo' chiudere: una
    riserva negata, inventata o gia' chiusa e' rifiutata e non scrive niente.
    Dell'uso si leggono solo i numeri: ogni altro campo resta fuori.
    `entry_id` (S02) e' l'id della voce: l'hub ci mette l'id del messaggio
    della risposta, cosi' `add_message` sa che quel costo e' gia' scritto.
    `details` (S02) porta i campi che la voce aveva quando la scriveva
    `add_message`: role, task_id, behavior_profile, behavior_audit,
    price_window, escalated, reason. Le chiavi sconosciute si ignorano.
    """
    details = details if isinstance(details, dict) else {}
    with _OPEN_LOCK:
        entry = _OPEN.pop(reservation.id, None)
    if entry is None or time.time() - entry[3] > _SETTLE_WINDOW_S:
        raise CostGateError("riserva sconosciuta, negata o gia' chiusa: nessun costo registrato")
    store, issued, agent, _ = entry
    usage = usage if isinstance(usage, dict) else {}
    actual, source = _actual_cost(issued, usage)
    cost_entry = CostLedgerEntry(
        id=str(entry_id or "").strip()[:64] or "costo-" + uuid.uuid4().hex[:16],
        provider=issued.provider,
        model=issued.model,
        role=_text(details, "role", 32) or ("agent" if agent else ""),
        task_id=_text(details, "task_id", 128),
        behavior_profile=_text(details, "behavior_profile", 200),
        price_window=_text(details, "price_window", 32),
        escalated=details.get("escalated") is True,
        reason=_text(details, "reason", 500),
        input_tokens=int(_number(usage.get("tokensIn"))),
        output_tokens=int(_number(usage.get("tokensOut"))),
        cached_tokens=int(_number(usage.get("cacheRead"))),
        estimated_cost=issued.estimated_cost_usd,
        actual_cost=_ceil6(actual),
        reservation_id=issued.id,
        cost_source=source,
    )
    store.record_cost(
        cost_entry, agent=agent, behavior_audit=_text(details, "behavior_audit", 20000)
    )
    return Settlement(
        reservation_id=issued.id,
        provider=issued.provider,
        model=issued.model,
        actual_cost_usd=cost_entry.actual_cost,
        cost_source=source,
        input_tokens=cost_entry.input_tokens,
        output_tokens=cost_entry.output_tokens,
        cached_tokens=cost_entry.cached_tokens,
        ledger_entry_id=cost_entry.id,
    )


class CostDenied(RuntimeError):
    """La porta dei costi non ha dato il via (`ask` o `deny`): il motivo e' per chi usa."""

    def __init__(self, reservation: Reservation):
        super().__init__(reservation.reason or "chiamata a pagamento non autorizzata")
        self.reservation = reservation


def request_for(
    agent: dict | None, *, tokens_in: int = 800, tokens_out: int = 400
) -> GovernorRequest | None:
    """La domanda per la porta dei costi di un agente; None se non si sa chi risponde."""
    agent = agent or {}
    provider = str(agent.get("provider") or "").strip()
    model = str(agent.get("model") or "").strip()
    if not provider or not model:
        return None
    return GovernorRequest(
        provider=provider,
        model=model,
        estimated_tokens_in=max(0, int(tokens_in)),
        estimated_tokens_out=max(0, int(tokens_out)),
        base_url=str(agent.get("baseUrl") or ""),
    )


class Metered:
    """Una chiamata a pagamento fuori dall'hub (S02): `guard` prima, `settle` dopo.

        with cost_governor.Metered(store, request, purpose="playground") as meter:
            meter.usage = providers.run(...)

    Se la porta non da' il via solleva `CostDenied` e la chiamata non parte
    (anche `ask`: fuori dall'hub nessuno puo' confermare). All'uscita la
    riserva si chiude sempre con `settle`, mai con `release`: con l'uso
    dichiarato, oppure con la stima se la chiamata e' fallita (il fornitore
    puo' aver addebitato). Con `request` None (servizio o modello mancanti)
    non c'e' niente da governare e il blocco gira com'e'.
    """

    def __init__(
        self,
        store,
        request: GovernorRequest | None,
        *,
        agent: dict | None = None,
        purpose: str = "",
    ):
        self.store = store
        self.request = request
        self.agent = agent
        self.purpose = purpose
        self.usage: dict | None = None
        self.reservation: Reservation | None = None
        self.settlement: Settlement | None = None

    def __enter__(self) -> Metered:
        if self.request is None:
            return self
        reservation = guard(self.store, self.request, agent=self.agent, purpose=self.purpose)
        if reservation.decision == "ask":
            self._ask_the_owner(reservation)
        if reservation.decision != "allow":
            raise CostDenied(reservation)
        self.reservation = reservation
        return self

    def _ask_the_owner(self, reservation: Reservation) -> None:
        """Come `hub._governor_check`: un `ask` va nell'Owner Inbox, la chiamata non parte."""
        # Import pigro: cognitive_service importa moduli che usano questo.
        from . import cognitive_service
        from .owner_inbox import InboxItem

        agent = self.agent or {}
        who = str(agent.get("name") or self.purpose or reservation.provider)
        ref = f"agent:{agent.get('id', '')}" if agent else f"costo:{self.purpose or 'chiamata'}"
        cognitive_service.SERVICE.enqueue(
            InboxItem(
                id=uuid.uuid4().hex[:12],
                kind="cost",
                resource_ref=ref,
                detail=f"{who} ({reservation.provider}/{reservation.model}): {reservation.reason}",
            )
        )

    def __exit__(self, exc_type, exc, tb) -> None:
        # None: l'eccezione del blocco risale sempre, la riserva e' gia' saldata.
        if self.reservation is not None:
            try:
                self.settlement = settle(self.reservation, self.usage or {})
            except CostGateError:
                pass  # scaduta dopo un giorno: non c'e' piu' niente da chiudere

    @property
    def cost_usd(self) -> float:
        """Il costo scritto nel registro, 0 se la chiamata non era governata."""
        return float(self.settlement.actual_cost_usd) if self.settlement else 0.0


def record_unconfirmed(ledger, work_order_id: str, operator_id: str) -> dict:
    """Una chiamata accettata a mano senza esito noto: conta come spesa pessimistica.

    La usa `acknowledge_unconfirmed` del flusso durevole: chi conferma non sa
    se il fornitore ha addebitato, quindi la spesa si scrive per eccesso.
    """
    amount = _ceil6(pessimistic_cost_usd({}))
    operator = str(operator_id or "operatore")[:64]
    entry = CostLedgerEntry(
        id="costo-" + uuid.uuid4().hex[:16],
        provider="sconosciuto",
        model="sconosciuto",
        task_id=str(work_order_id or "")[:64],
        estimated_cost=amount,
        actual_cost=amount,
        reason=f"esito non confermato, accettato da {operator}",
        cost_source="pessimistico",
    )
    return ledger.write_cost(entry, outcome="non confermato")
