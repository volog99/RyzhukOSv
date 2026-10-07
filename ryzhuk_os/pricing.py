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
import json
import threading
from pathlib import Path

import httpx

AS_OF = "2026-09-20"
OPENROUTER_MODELS = "https://openrouter.ai/api/v1/models"

# Pricing Calendar (T-006): il listino DeepSeek in configurazione, non nel
# codice. `_deepseek_peak` e TABLE restano solo la riserva usata quando il
# file manca o non conosce il modello richiesto - nessuna regressione.
_REPO_ROOT = Path(__file__).resolve().parents[1]
CALENDAR_EXAMPLE = _REPO_ROOT / "schemas" / "pricing-calendar.example.json"
CALENDAR_PATH = _REPO_ROOT / "data" / "pricing" / "calendar.json"
_WEEKDAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
STALE_AFTER_DAYS = 30

# provider -> modello -> {in, out, cacheRead, cacheWrite} in dollari per
# milione
TABLE: dict[str, dict[str, dict]] = {
    "anthropic": {
        "claude-opus-5": {"in": 5.0, "out": 25.0},
        "claude-sonnet-5": {"in": 2.0, "out": 10.0},
        "claude-haiku-4-5-20251001": {"in": 1.0, "out": 5.0},
        "claude-fable-5-1": {"in": 10.0, "out": 50.0},
    },
    "deepseek": {
        # picco: lun-ven 01:00-04:00 e 06:00-10:00 UTC. Fuori: meta' prezzo.
        "deepseek-v4-pro": {
            "in": 1.32,
            "out": 3.96,
            "cacheRead": 0.044,
            "offPeak": 0.5,
        },
        "deepseek-flash": {"in": 0.30, "out": 1.20, "cacheRead": 0.006, "offPeak": 0.5},
    },
}

# Anthropic non pubblica una tariffa per la cache: e' un moltiplicatore della
# tariffa di ingresso, lo stesso per tutti i modelli.
CACHE_READ_FACTOR = 0.1
CACHE_WRITE_FACTOR = 1.25

DOWNLOADED: dict[str, dict] = {}  # id OpenRouter -> tariffe, se scaricate
DOWNLOADED_AT = ""
LOCK = threading.Lock()


def _deepseek_peak(when: dt.datetime) -> bool:
    """Peak hours are 01:00-04:00 and 06:00-10:00 UTC, Monday through Friday."""
    if when.weekday() >= 5:
        return False
    hour = when.hour + when.minute / 60
    return (1 <= hour < 4) or (6 <= hour < 10)


def _ensure_calendar_file() -> None:
    """Copies the example calendar into `data/` the first time it is missing."""
    if CALENDAR_PATH.exists() or not CALENDAR_EXAMPLE.exists():
        return
    try:
        CALENDAR_PATH.parent.mkdir(parents=True, exist_ok=True)
        CALENDAR_PATH.write_text(
            CALENDAR_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8"
        )
    except OSError:
        pass  # senza calendario si torna alla riserva - mai un errore bloccante


def load_calendar() -> dict | None:
    """The calendar document, or None when it is missing or unreadable."""
    _ensure_calendar_file()
    if not CALENDAR_PATH.exists():
        return None
    try:
        data = json.loads(CALENDAR_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _in_window(when: dt.datetime, window: dict) -> bool:
    days = window.get("days") or []
    if days and _WEEKDAY_NAMES[when.weekday()] not in days:
        return False
    start = str(window.get("startUtc") or "00:00")
    end = str(window.get("endUtc") or "24:00")

    def _minutes(hhmm: str) -> float:
        try:
            h, m = hhmm.split(":")
            return int(h) * 60 + int(m)
        except (ValueError, AttributeError):
            return 0.0

    now_min = when.hour * 60 + when.minute
    return _minutes(start) <= now_min < _minutes(end)


def _calendar_row(
    calendar: dict, provider: str, model: str, when: dt.datetime
) -> dict | None:
    for row in calendar.get("rows") or []:
        if row.get("provider") != provider or row.get("model") != model:
            continue
        valid_from = str(row.get("validFrom") or "")
        valid_to = str(row.get("validTo") or "")
        today = when.date().isoformat()
        if valid_from and today < valid_from:
            continue
        if valid_to and today > valid_to:
            continue
        return row
    return None


def calendar_window_for(provider: str, model: str, when: dt.datetime) -> str:
    """ "peak" or "off_peak" for this model at this instant, "" if unknown."""
    calendar = load_calendar()
    if not calendar:
        return (
            "peak"
            if _deepseek_peak(when)
            else "off_peak" if provider == "deepseek" else ""
        )
    row = _calendar_row(calendar, provider, model, when)
    if not row:
        return ""
    peak = any(_in_window(when, w) for w in row.get("peakWindows") or [])
    return "peak" if peak else "off_peak"


def rates(provider: str, model: str, when: dt.datetime | None = None) -> dict | None:
    """The rates for one model, or None when it is not in any list."""
    model = (model or "").strip()
    provider = (provider or "").strip()
    if provider == "openrouter":
        with LOCK:
            downloaded = DOWNLOADED.get(model)
        return dict(downloaded) if downloaded else None

    when = when or dt.datetime.now(dt.timezone.utc)

    calendar = load_calendar()
    row = _calendar_row(calendar, provider, model, when) if calendar else None
    if row:
        peak = any(_in_window(when, w) for w in row.get("peakWindows") or [])
        factor = 1.0 if peak else float(row.get("offPeakMultiplier") or 1.0)
        return {
            "in": row["in"] * factor,
            "out": row["out"] * factor,
            "cacheRead": row.get("cacheRead", row["in"] * CACHE_READ_FACTOR) * factor,
            "cacheWrite": row.get("cacheWrite", row["in"] * CACHE_WRITE_FACTOR)
            * factor,
        }

    table_row = (TABLE.get(provider) or {}).get(model)
    if not table_row:
        return None
    factor = 1.0
    if table_row.get("offPeak") and not _deepseek_peak(when):
        factor = float(table_row["offPeak"])
    return {
        "in": table_row["in"] * factor,
        "out": table_row["out"] * factor,
        "cacheRead": table_row.get("cacheRead", table_row["in"] * CACHE_READ_FACTOR)
        * factor,
        "cacheWrite": table_row.get("cacheWrite", table_row["in"] * CACHE_WRITE_FACTOR)
        * factor,
    }


def missed_saving(
    provider: str, model: str, when: dt.datetime, actual_cost: float
) -> float:
    """How much less this call would have cost in the next economy window.

    Zero off the peak, or for a model with no off-peak discount at all: there
    is nothing missed when the price paid was already the cheapest one.
    """
    if actual_cost <= 0:
        return 0.0
    calendar = load_calendar()
    row = _calendar_row(calendar, provider, model, when) if calendar else None
    if row:
        if not any(_in_window(when, w) for w in row.get("peakWindows") or []):
            return 0.0
        multiplier = float(row.get("offPeakMultiplier") or 1.0)
        return round(actual_cost * (1 - multiplier), 6)
    table_row = (TABLE.get(provider) or {}).get(model)
    if not table_row or not table_row.get("offPeak"):
        return 0.0
    if not _deepseek_peak(when):
        return 0.0
    return round(actual_cost * (1 - float(table_row["offPeak"])), 6)


def next_economy_window(
    provider: str, model: str, when: dt.datetime, usage: dict
) -> tuple[str, float]:
    """Quando e a quanto costerebbe la stessa chiamata nella prossima fascia
    economica. Se si e' gia' fuori picco, la finestra e' adesso (usato dal
    Cost Governor, che non calcola prezzi da solo)."""
    now_cost, _ = cost(usage, provider, model, when)
    saving = missed_saving(provider, model, when, now_cost)
    if saving <= 0:
        return when.isoformat(), now_cost

    calendar = load_calendar()
    row = _calendar_row(calendar, provider, model, when) if calendar else None
    windows = row.get("peakWindows") if row else None
    if not windows:
        windows = [
            {"days": list(_WEEKDAY_NAMES[:5]), "startUtc": "01:00", "endUtc": "04:00"},
            {"days": list(_WEEKDAY_NAMES[:5]), "startUtc": "06:00", "endUtc": "10:00"},
        ]
    ends_today = [w for w in windows if _in_window(when, w)]
    if ends_today:
        end_hhmm = ends_today[0].get("endUtc", "24:00")
        hour, minute = (int(x) for x in end_hhmm.split(":"))
        ends_at = when.replace(hour=hour % 24, minute=minute, second=0, microsecond=0)
        if hour >= 24:
            ends_at += dt.timedelta(days=1)
    else:
        ends_at = when
    economy_cost, _ = cost(usage, provider, model, ends_at)
    return ends_at.isoformat(), economy_cost


def calendar_state() -> dict:
    """What the panel needs to show the calendar rows, `stale` included."""
    calendar = load_calendar()
    if not calendar:
        return {"present": False, "asOf": "", "rows": []}
    now = dt.datetime.now(dt.timezone.utc)
    rows = []
    for row in calendar.get("rows") or []:
        verified_at = str(row.get("verifiedAt") or "")
        stale = True
        if verified_at:
            try:
                verified = dt.datetime.fromisoformat(verified_at).replace(
                    tzinfo=dt.timezone.utc
                )
                stale = (now - verified).days > STALE_AFTER_DAYS
            except ValueError:
                stale = True
        rows.append({**row, "stale": stale})
    return {"present": True, "asOf": calendar.get("asOf", ""), "rows": rows}


def verify_calendar(provider: str = "", model: str = "") -> dict:
    """Marks matching rows verified today. Empty filters verify every row."""
    calendar = load_calendar()
    if not calendar:
        return {"present": False, "rows": []}
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    changed = []
    for row in calendar.get("rows") or []:
        if provider and row.get("provider") != provider:
            continue
        if model and row.get("model") != model:
            continue
        row["verifiedAt"] = today
        changed.append(row)
    if changed:
        try:
            CALENDAR_PATH.parent.mkdir(parents=True, exist_ok=True)
            CALENDAR_PATH.write_text(
                json.dumps(calendar, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError:
            pass
    return calendar_state()


def cost(
    usage: dict, provider: str, model: str, when: dt.datetime | None = None
) -> tuple[float, str]:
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
    total = (
        fresh * table["in"]
        + cache_read * table["cacheRead"]
        + cache_write * table["cacheWrite"]
        + int(usage.get("tokensOut") or 0) * table["out"]
    ) / 1_000_000
    return round(total, 6), "listino"


def refresh(url: str = OPENROUTER_MODELS, timeout: float = 8.0) -> int:
    """Downloads OpenRouter's price list. Returns how many models it learned.

    OpenRouter publishes its prices, so for those models there is no reason to
    keep a copy that ages. Everything else stays on the table above.
    """
    global DOWNLOADED_AT
    try:
        payload = httpx.get(url, timeout=timeout).json()
    except Exception:  # noqa: BLE001 - offline e' normale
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
        return {
            "asOf": AS_OF,
            "downloaded": len(DOWNLOADED),
            "downloadedAt": DOWNLOADED_AT,
            "providers": sorted(TABLE) + (["openrouter"] if DOWNLOADED else []),
        }
