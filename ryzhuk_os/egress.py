"""Punto unico per il testo che esce dal nostro processo (spec progetti 7.4).

`outbound(text, dest)` si chiama sul testo appena prima dell'invio, verso un
modello o un servizio. Toglie, mettendo `[riservato]`:
- i valori dei file sensibili (`files.is_sensitive`) delle radici note (la
  cartella del progetto e quella della plancia): valori dopo `=`, `:` o spazio
  lunghi almeno 8 caratteri, corpi PEM, e per i file senza struttura
  `chiave=valore` ogni riga di almeno 8 caratteri;
- come corrispondenze letterali, i valori del vault (`credential_secrets`),
  di `data/token.txt`, `data/assistant_peer_token.txt`, `data/fernet.key`,
  `data/registro.key` (forma protetta e valore dopo `unseal`) e delle
  impostazioni con segreti in chiaro (`IMPOSTAZIONI_SEGRETE`);
poi applica `guardrails.redact`. Annota destinazione e byte tolti, mai il valore.

Limite dichiarato: un segreto trasformato (base64, spezzato su piu' righe,
dentro un'immagine) esce lo stesso; il filtro non e' una garanzia sul contenuto.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from . import files, guardrails

LOG = logging.getLogger("ryzhuk_os.egress")

RISERVATO = "[riservato]"
MIN_VALORE = 8  # valori ricavati dai file sensibili (spec 7.4)
MIN_LETTERALE = 6  # valori letterali piu' corti romperebbero il testo senza proteggere nulla
IMPOSTAZIONI_SEGRETE = (
    "telegram_token",
    "pushover_token",
    "smtp_password",
    "embedding_key",
    "avvisi_webhook",
)
FILE_DATI = ("token.txt", "assistant_peer_token.txt", "fernet.key")
FILE_SIGILLATI = ("registro.key",)  # contenuto protetto con `store.seal`
SALTATE = files.NASCOSTE | {".claude", ".mypy_cache", ".ruff_cache", ".pytest_cache"}
MAX_FILE_VISTI = 20_000  # oltre, la cartella non si guarda tutta (limite dichiarato)
MAX_BYTE_FILE = 256 * 1024
CACHE_SECONDI = 5.0  # quanto vale l'elenco dei file sensibili prima di riguardare

PLANCIA = Path(__file__).resolve().parents[1]
_SEPARATORI = re.compile(r"[=:\s]")


class EgressError(RuntimeError):
    """Il filtro d'uscita non puo' leggere i segreti: l'invio non parte."""


_lock = threading.Lock()
_store: Any = None
_roots: Callable[[], Iterable[Any]] = lambda: [PLANCIA]  # noqa: E731
_data_dir: Path = PLANCIA / "data"
_cache_paths: tuple[float, tuple[str, ...], list[Path]] | None = None
_cache_valori: dict[str, tuple[int, int, frozenset[str]]] = {}


def configure(
    store: Any = None,
    roots: Callable[[], Iterable[Any]] | None = None,
    data_dir: str | Path | None = None,
) -> None:
    """Aggancia archivio, radici note e cartella `data/`. Senza argomenti: i valori di base."""
    global _store, _roots, _data_dir
    with _lock:
        _store = store
        _roots = roots or (lambda: [PLANCIA])
        _data_dir = Path(data_dir) if data_dir else PLANCIA / "data"
    refresh()


def refresh() -> None:
    """Dimentica l'elenco dei file sensibili: il prossimo invio riguarda le cartelle."""
    global _cache_paths
    with _lock:
        _cache_paths = None
        _cache_valori.clear()


def _radici() -> tuple[str, ...]:
    out: list[str] = []
    for r in _roots() or ():
        if not r:
            continue
        p = str(Path(r).resolve())
        if p not in out:
            out.append(p)
    return tuple(out)


def _sensitive_paths(radici: tuple[str, ...]) -> list[Path]:
    global _cache_paths
    now = time.monotonic()
    with _lock:
        cached = _cache_paths
        if cached and cached[1] == radici and now - cached[0] < CACHE_SECONDI:
            return cached[2]
    found: list[Path] = []
    seen = 0
    for radice in radici:
        if not os.path.isdir(radice):
            continue
        for d, dirs, names in os.walk(radice):
            dirs[:] = [x for x in dirs if x not in SALTATE]
            seen += len(names)
            found.extend(Path(d) / n for n in names if files.is_sensitive(n))
            if seen > MAX_FILE_VISTI:
                LOG.warning("filtro d'uscita: %s ha troppi file, guardati i primi", radice)
                break
    with _lock:
        _cache_paths = (now, radici, found)
    return found


def _read(path: Path) -> str:
    """Il testo del file, o vuoto se manca, e' illeggibile o e' binario."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(MAX_BYTE_FILE)
    except OSError:
        return ""
    if b"\x00" in raw:
        return ""
    return raw.decode("utf-8", "replace")


def _pulito(value: str) -> str:
    return value.strip().rstrip(",;").strip().strip("\"'").strip()


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


def values_from_text(text: str) -> set[str]:
    """I valori da togliere che un file sensibile porta (regole della spec 7.4)."""
    out: set[str] = set()
    try:
        out.update(_strings(json.loads(text)))
    except ValueError:
        pass
    in_pem = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("-----"):
            in_pem = "BEGIN" in line
            continue
        first = _SEPARATORI.search(line)
        if in_pem or first is None:
            out.add(line)
            continue
        candidates = [line[first.end() :]]
        for sep in ("=", ":"):
            if sep in line:
                candidates.append(line.rsplit(sep, 1)[1])
        candidates.append(line.split()[-1])
        out.update(_pulito(c) for c in candidates)
    return {v for v in out if len(v) >= MIN_VALORE}


def _file_values(path: Path) -> frozenset[str]:
    try:
        st = path.stat()
    except OSError:
        return frozenset()
    key = str(path)
    with _lock:
        cached = _cache_valori.get(key)
    if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
        return cached[2]
    values = frozenset(values_from_text(_read(path)))
    with _lock:
        _cache_valori[key] = (st.st_mtime_ns, st.st_size, values)
    return values


def _literal_values(store: Any, data_dir: Path) -> set[str]:
    from .store import unseal  # importazione tardiva: niente giri

    out: set[str] = set()
    for name in FILE_DATI:
        content = _read(data_dir / name).strip()
        out.add(content)
        out.update(line.strip() for line in content.splitlines())
    for name in FILE_SIGILLATI:
        content = _read(data_dir / name).strip()
        if content:
            out.add(content)
            out.add(unseal(content).strip())
    if store is not None:
        try:
            out.update(_strings(list(store.credential_secrets().values())))
            for key in IMPOSTAZIONI_SEGRETE:
                out.update(_strings(store.setting(key)))
        except Exception as exc:  # noqa: BLE001 - qualunque guasto ferma l'invio
            LOG.error("filtro d'uscita: lettura dei segreti non riuscita (%s)", type(exc).__name__)
            raise EgressError(
                "il filtro d'uscita non riesce a leggere le chiavi salvate: invio fermato"
            ) from exc
    return {v.strip() for v in out if v and len(v.strip()) >= MIN_LETTERALE}


def secrets() -> set[str]:
    """Tutti i valori che non devono uscire (per i test e per i controlli)."""
    with _lock:
        store, data_dir = _store, _data_dir
    values = _literal_values(store, data_dir)
    for path in _sensitive_paths(_radici()):
        values.update(_file_values(path))
    return values


def outbound(text: str | None, dest: str | None) -> str:
    """Il testo pronto per uscire verso `dest`: segreti tolti, poi `redact`."""
    if not text:
        return ""
    values = secrets()
    removed = 0
    out = text
    if values:
        pattern = re.compile("|".join(re.escape(v) for v in sorted(values, key=len, reverse=True)))

        def _sub(match: re.Match[str]) -> str:
            nonlocal removed
            removed += len(match.group(0).encode("utf-8"))
            return RISERVATO

        out = pattern.sub(_sub, out)
    out = guardrails.redact(out)
    if removed:
        LOG.info("uscita verso %s: %d byte riservati tolti", dest or "?", removed)
    return out
