"""Dati per la nuova grafica della plancia (T-102, GRAFICA-G): salute, pannello
errori e modello attivo.

Nessuna interfaccia e nessun server qui: funzioni pure che il server chiama dalle
rotte `GET /api/health`, `GET /api/errors` e `GET /api/models/active`. Regola del
blocco G: solo dati reali. Cio' che non si puo' dedurre dai dati resta vuoto
(stringa vuota o `None`), mai un testo di fantasia.
"""

from __future__ import annotations

import datetime as dt
import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from typing import Any

from . import assistant_adapter, pricing, providers
from .health import STATUSES, HealthCheck, summarize

OLLAMA_TIMEOUT = 1.0  # secondi: la salute non deve mai aspettare
OLLAMA_CACHE = 15.0  # secondi di validita' dell'ultima risposta
LOCAL_PROVIDERS = ("ollama",)

_LABELS = {
    "registro_firmato": "Registro firmato",
    "governor": "Governor",
    "tool": "Strumenti",
    "emergenza": "Arresto di emergenza",
    "ollama": "Ollama",
    "scheduler": "Pianificatore",
    "terminale": "Terminale",
}

_ollama_cache: dict[str, tuple[float, tuple[bool, str]]] = {}
_ollama_lock = threading.Lock()


# ----------------------------------------------------------------------- salute


def probe_ollama(
    base: str = "",
    timeout: float = OLLAMA_TIMEOUT,
    now: Callable[[], float] = time.monotonic,
    opener: Callable[..., Any] | None = None,
) -> tuple[bool, str]:
    """Ollama risponde? (raggiungibile, frase). Risposta tenuta 15 s per indirizzo."""
    url = (base or providers.DEFAULT_BASE["ollama"]).rstrip("/")
    with _ollama_lock:
        cached = _ollama_cache.get(url)
        if cached and now() - cached[0] < OLLAMA_CACHE:
            return cached[1]
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(url + "/api/tags", timeout=timeout) as response:
            payload = json.loads(
                response.read().decode("utf-8", errors="replace") or "{}"
            )
        count = len(payload.get("models") or []) if isinstance(payload, dict) else 0
        result = (True, f"Ollama risponde su {url}: {count} modelli installati.")
    except (OSError, ValueError, urllib.error.URLError):
        result = (False, f"Ollama non risponde su {url}.")
    with _ollama_lock:
        _ollama_cache[url] = (now(), result)
    return result


def clear_ollama_cache() -> None:
    with _ollama_lock:
        _ollama_cache.clear()


def _core_details(check: HealthCheck, mode_value: str) -> str:
    """La frase in italiano per un controllo di base (che nasce senza `detail`)."""
    text = {
        ("registro_firmato", "healthy"): "Il registro firmato è integro.",
        (
            "registro_firmato",
            "degraded",
        ): "La verifica del registro firmato non è riuscita.",
        ("governor", "healthy"): f"Il Governor è in modalità {mode_value}.",
        (
            "governor",
            "degraded",
        ): f"Il Governor è in modalità {mode_value}: non è autonomo.",
        (
            "tool",
            "healthy",
        ): "Nessun interruttore di sicurezza degli strumenti è aperto.",
        ("tool", "degraded"): "Un interruttore di sicurezza degli strumenti è aperto.",
        ("emergenza", "healthy"): "Nessun arresto di emergenza attivo.",
        (
            "emergenza",
            "unavailable",
        ): "Un arresto di emergenza è attivo: il lavoro è bloccato.",
    }
    return text.get((check.component, check.status), "")


def health_report(
    store: Any,
    compute_control: Any,
    scheduler: Any = None,
    terminals: Any = None,
    ollama: Callable[[], tuple[bool, str]] | None = None,
) -> dict[str, Any]:
    """`health.summarize` sui componenti misurabili di Ryzhuk OS, ognuno con `detail`.

    Aggiunge `items` (componente, stato, frase) per chi disegna l'elenco. I
    componenti opzionali compaiono solo se il processo li ha (scheduler,
    terminali); Ollama si interroga con timeout breve e cache di 15 s.
    """
    mode = assistant_adapter.governor_mode(store)
    emergency = assistant_adapter.emergency_indicators(store, compute_control)
    blocked = any(bool(indicator["active"]) for indicator in emergency.values())
    base = assistant_adapter.core_health_checks(
        store, mode, store.tools.summary(), blocked
    )
    checks = [
        HealthCheck(c.component, c.status, c.detail or _core_details(c, mode.value))
        for c in base
    ]
    reachable, sentence = (ollama or probe_ollama)()
    checks.append(
        HealthCheck("ollama", "healthy" if reachable else "degraded", sentence)
    )
    if scheduler is not None:
        running = bool(getattr(scheduler, "running", False))
        checks.append(
            HealthCheck(
                "scheduler",
                "healthy" if running else "degraded",
                (
                    "Il pianificatore è in funzione."
                    if running
                    else "Il pianificatore non è in funzione: le attività programmate non partono."
                ),
            )
        )
    if terminals is not None:
        sessions = terminals.list_sessions()
        alive = sum(1 for s in sessions if s.get("alive"))
        checks.append(HealthCheck("terminale", "healthy", f"{alive} sessioni attive su {
                    len(sessions)}."))
    report = summarize(checks)
    report["items"] = [
        {
            "component": c.component,
            "label": _LABELS.get(c.component, c.component),
            "status": c.status,
            "detail": c.detail,
        }
        for c in checks
    ]
    return report


# ----------------------------------------------------------------------- errori


def _iso(timestamp: float | None) -> str | None:
    if not timestamp:
        return None
    return dt.datetime.fromtimestamp(timestamp, tz=dt.timezone.utc).isoformat(
        timespec="seconds"
    )


def _entry(
    ident: str,
    severity: str,
    source: str,
    title: str,
    cause: str = "",
    log: list[str] | None = None,
    at: str | None = None,
    suggestion: str = "",
) -> dict[str, Any]:
    return {
        "id": ident,
        "severity": severity,
        "source": source,
        "title": title,
        "cause": cause,
        "impact": "",
        "suggestion": suggestion,
        "log": log or [],
        "at": at,
    }


def _run_lines(log: list[dict]) -> list[str]:
    lines = []
    for row in log:
        node = str(row.get("node", ""))
        for key in ("error", "text", "branch", "turns"):
            if key in row:
                lines.append(f"{node}: {row[key]}"[:400])
                break
    return lines


def errors_report(
    health: dict[str, Any], alerts: Iterable[dict], runs: Iterable[Any]
) -> dict[str, Any]:
    """L'elenco unico del pannello errori (RFC-023 §3.1).

    Tre fonti: avvisi `grave` recenti, componenti di salute non sani, passi di
    flusso finiti in errore. Ordine: gravi, degradati, flussi; a parita' i piu'
    recenti prima. `cause`, `impact`, `suggestion` restano vuoti se ignoti.
    """
    items: list[dict[str, Any]] = []
    for alert in alerts:
        if alert.get("livello") != "grave":
            continue
        text = str(alert.get("testo") or "")
        at = alert.get("at")
        items.append(
            _entry(
                f"avviso-{int(float(at or 0) * 1000)}-{alert.get('tipo', '')}",
                "grave",
                str(alert.get("tipo") or "avviso"),
                text.splitlines()[0][:140] if text else "Avviso grave",
                log=[text] if text else [],
                at=_iso(float(at)) if at else None,
            )
        )
    for row in health.get("items", []):
        status = row.get("status")
        if status not in STATUSES or status == "healthy":
            continue
        label = row.get("label") or row.get("component")
        ollama_hint = "Avvia Ollama o controlla l'indirizzo nei modelli locali."
        items.append(
            _entry(
                "salute-" + str(row.get("component")),
                "grave" if status == "unavailable" else "degradato",
                "salute",
                (
                    f"{label} non disponibile"
                    if status == "unavailable"
                    else f"{label} degradato"
                ),
                cause=str(row.get("detail") or ""),
                suggestion=ollama_hint if row.get("component") == "ollama" else "",
            )
        )
    for run in runs:
        nodes = getattr(run, "nodes", {}) or {}
        lines = _run_lines(list(getattr(run, "log", []) or []))
        for index, row in enumerate(list(getattr(run, "log", []) or [])):
            if "error" not in row:
                continue
            node_id = str(row.get("node", ""))
            name = (nodes.get(node_id) or {}).get("label") or node_id
            items.append(
                _entry(
                    f"flusso-{getattr(run, 'id', '')}-{node_id}",
                    "flusso",
                    "flusso",
                    f"Errore nel passo «{name}» di un flusso",
                    cause=str(row["error"])[:400],
                    log=lines[: index + 1],
                )
            )
    order = {"grave": 0, "degradato": 1, "flusso": 2}
    items.sort(key=lambda e: e["at"] or "", reverse=True)  # recenti prima...
    # ...poi per gravita' (stabile)
    items.sort(key=lambda e: order[e["severity"]])
    return {"errors": items, "count": len(items)}


# ------------------------------------------------------------- modello attivo


def _euro(value: float) -> str:
    return "€ " + f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def active_model(store: Any) -> dict[str, Any]:
    """Il modello che la plancia usa ora: quello dell'ultima chiamata registrata.

    La fonte e' il registro costi (`cost_ledger`, una riga per chiamata AI
    prezzata). Non esiste un modello «predefinito» da leggere nel processo, quindi
    senza storia la risposta e' `source: "nessuno"` con i campi vuoti.
    """
    empty: dict[str, Any] = {
        "model": None,
        "provider": None,
        "role": None,
        "cost_hint": None,
        "source": "nessuno",
    }
    try:
        row = store._row(  # noqa: SLF001 - lettura del registro costi, nessun accessor pubblico
            "SELECT provider, model, role FROM cost_ledger"
            " WHERE model != '' AND model != 'sconosciuto'"
            " ORDER BY created_at DESC, rowid DESC LIMIT 1"
        )
    except (
        Exception
    ):  # noqa: BLE001 - un registro illeggibile non deve rompere la plancia
        row = None
    if not row:
        return empty
    provider, model = str(row["provider"]), str(row["model"])
    hint: str | None = None
    if provider in LOCAL_PROVIDERS:
        hint = _euro(0)
    else:
        rates = pricing.rates(provider, model)
        if rates:
            hint = "$ {} / {} per 1M token (ingresso / uscita)".format(
                f"{rates['in']:.2f}".replace(".", ","),
                f"{rates['out']:.2f}".replace(".", ","),
            )
    return {
        "model": model,
        "provider": provider,
        "role": str(row.get("role") or "") or None,
        "cost_hint": hint,
        "source": "ultima_chiamata",
    }
