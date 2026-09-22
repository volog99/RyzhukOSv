"""What a reply actually cost, and how that number was arrived at.

Three sources, in this order, and the number always says which one it came
from - a cost whose origin is unknown is worse than no cost at all:

    dichiarato   il servizio lo ha detto (OpenRouter, Claude Code)
    listino      calcolato dai prezzi qui sotto, o da quelli scaricati
    sconosciuto  modello fuori listino: si contano i token, non i soldi

The table is dated. Prices change and a hard-coded number that pretends to be
current is a lie with a decimal point, so every row carries AS_OF and the page
shows it. Whoever reads a total knows how old the arithmetic behind it is.

Prices are dollars per million tokens. DeepSeek charges by the clock - full
price inside its peak window, half outside - so its rows carry both and the
right one is picked from the timestamp of the message being priced, not from
the moment somebody opens the page.
"""

from __future__ import annotations

import datetime as dt
import threading

import httpx

AS_OF = "2026-09-20"
OPENROUTER_MODELS = "https://openrouter.ai/api/v1/models"

# provider -> modello -> {in, out, cacheRead, cacheWrite} in dollari per milione
TABLE: dict[str, dict[str, dict]] = {
    "anthropic": {
        "claude-opus-5": {"in": 5.0, "out": 25.0},
        "claude-sonnet-5": {"in": 2.0, "out": 10.0},
        "claude-haiku-4-5-20251001": {"in": 1.0, "out": 5.0},
        "claude-fable-5-1": {"in": 10.0, "out": 50.0},
    },
    "deepseek": {
        # picco: lun-ven 01:00-04:00 e 06:00-10:00 UTC. Fuori: meta' prezzo.
        "deepseek-v4-pro": {"in": 1.32, "out": 3.96, "cacheRead": 0.044,
                            "offPeak": 0.5},
        "deepseek-flash": {"in": 0.30, "out": 1.20, "cacheRead": 0.006,
                           "offPeak": 0.5},
    },
}

# Anthropic non pubblica una tariffa per la cache: e' un moltiplicatore della
# tariffa di ingresso, lo stesso per tutti i modelli.
CACHE_READ_FACTOR = 0.1
CACHE_WRITE_FACTOR = 1.25

DOWNLOADED: dict[str, dict] = {}      # id OpenRouter -> tariffe, se scaricate
DOWNLOADED_AT = ""
LOCK = threading.Lock()


def _deepseek_peak(when: dt.datetime) -> bool:
    """Peak hours are 01:00-04:00 and 06:00-10:00 UTC, Monday through Friday."""
    if when.weekday() >= 5:
        return False
    hour = when.hour + when.minute / 60
    return (1 <= hour < 4) or (6 <= hour < 10)


def rates(provider: str, model: str, when: dt.datetime | None = None) -> dict | None:
    """The rates for one model, or None when it is not in any list."""
    model = (model or "").strip()
    provider = (provider or "").strip()
    if provider == "openrouter":
        with LOCK:
            downloaded = DOWNLOADED.get(model)
        return dict(downloaded) if downloaded else None

    row = (TABLE.get(provider) or {}).get(model)
    if not row:
        return None
    when = when or dt.datetime.now(dt.timezone.utc)
    factor = 1.0
    if row.get("offPeak") and not _deepseek_peak(when):
        factor = float(row["offPeak"])
    out = {
        "in": row["in"] * factor,
        "out": row["out"] * factor,
        "cacheRead": row.get("cacheRead", row["in"] * CACHE_READ_FACTOR) * factor,
        "cacheWrite": row.get("cacheWrite", row["in"] * CACHE_WRITE_FACTOR) * factor,
    }
    return out


def cost(usage: dict, provider: str, model: str,
         when: dt.datetime | None = None) -> tuple[float, str]:
    """Dollars for one reply, and where the figure came from.

    A declared cost wins over any arithmetic: the service knows what it
    charged, this table only knows what it published.
    """
    declared = usage.get("costUsd")
    if isinstance(declared, (int, float)) and declared > 0:
        return float(declared), "dichiarato"

    table = rates(provider, model, when)
    if not table:
        return 0.0, "sconosciuto"

    cache_read = int(usage.get("cacheRead") or 0)
    cache_write = int(usage.get("cacheWrite") or 0)
    # tokensIn comprende cio' che e' stato letto dalla cache: quella parte si
    # paga alla tariffa della cache, non a quella piena.
    fresh = max(0, int(usage.get("tokensIn") or 0) - cache_read - cache_write)
    total = (fresh * table["in"]
             + cache_read * table["cacheRead"]
             + cache_write * table["cacheWrite"]
             + int(usage.get("tokensOut") or 0) * table["out"]) / 1_000_000
    return round(total, 6), "listino"


def refresh(url: str = OPENROUTER_MODELS, timeout: float = 8.0) -> int:
    """Downloads OpenRouter's price list. Returns how many models it learned.

    OpenRouter publishes its prices, so for those models there is no reason to
    keep a copy that ages. Everything else stays on the table above.
    """
    global DOWNLOADED_AT
    try:
        payload = httpx.get(url, timeout=timeout).json()
    except Exception:                      # noqa: BLE001 - offline e' normale
        return 0
    learned = {}
    for row in payload.get("data") or []:
        price = row.get("pricing") or {}
        try:
            learned[row["id"]] = {
                "in": float(price.get("prompt") or 0) * 1_000_000,
                "out": float(price.get("completion") or 0) * 1_000_000,
                "cacheRead": float(price.get("input_cache_read") or 0) * 1_000_000,
                "cacheWrite": float(price.get("input_cache_write") or 0) * 1_000_000,
            }
        except (KeyError, TypeError, ValueError):
            continue
    if not learned:
        return 0
    with LOCK:
        DOWNLOADED.clear()
        DOWNLOADED.update(learned)
        DOWNLOADED_AT = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    return len(learned)


def state() -> dict:
    """What the page needs to say about where these numbers come from."""
    with LOCK:
        return {"asOf": AS_OF, "downloaded": len(DOWNLOADED),
                "downloadedAt": DOWNLOADED_AT,
                "providers": sorted(TABLE) + (["openrouter"] if DOWNLOADED else [])}
