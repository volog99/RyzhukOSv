"""Punto unico per il testo che esce dal nostro processo (spec progetti 7.4).

`outbound(text, dest)` si chiama sul testo appena prima dell'invio, verso un
modello o un servizio. Toglie, mettendo `[riservato]`:
- i valori dei file sensibili (`files.is_sensitive`) delle radici note (la
  cartella del progetto e quella della plancia, anche nelle loro `data/` tranne
  quella della plancia): valori dopo `=` o `:` lunghi almeno 8 caratteri, corpi
  PEM, righe senza separatori, nei JSON i valori delle chiavi sensibili; mai
  commenti, valori comuni (`VALORI_COMUNI`) e URL senza credenziali;
- come corrispondenze letterali, i valori del vault (`credential_secrets`),
  di `data/token.txt`, `data/assistant_peer_token.txt`, `data/fernet.key`,
  `data/registro.key` (forma protetta e valore dopo `unseal`) e delle
  impostazioni con segreti in chiaro (`IMPOSTAZIONI_SEGRETE`);
poi toglie le credenziali riconoscibili (`guardrails.redact_credentials`: `Bearer ...`,
`X-Hub-Token: ...`). Hash, SHA di git, date, numeri ed email restano: la redazione
dei dati personali e' facoltativa (`redazione_pii`, `guardrails.redact_personal`) e
anche con lei accesa il digest sha256 etichettato esce intero. Deviazione dalla
spec 7.4, che chiedeva tutto `redact`: decisa da Carlo il 10/12/2026, da confermare
dal capo. Annota destinazione e byte tolti, mai il valore.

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
from urllib.parse import urlsplit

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
# `data` si scende nelle radici del progetto; si salta solo la `data/` della plancia,
# gia' letta per valori letterali da `_literal_values`.
SALTATE = (files.NASCOSTE - {"data"}) | {".claude", ".mypy_cache", ".ruff_cache", ".pytest_cache"}
MAX_FILE_VISTI = 20_000  # oltre, la cartella non si guarda tutta (limite dichiarato)
MAX_BYTE_FILE = 256 * 1024
CACHE_SECONDI = 5.0  # quanto valgono elenco dei file sensibili e valori letterali
# Valori di configurazione comuni: nei file sensibili non sono segreti, e toglierli
# romperebbe il testo senza proteggere nulla.
VALORI_COMUNI = frozenset(
    {
        "localhost",
        "127.0.0.1",
        "0.0.0.0",
        "::1",
        "production",
        "development",
        "staging",
        "testing",
        "postgres",
        "postgresql",
        "mysql",
        "sqlite",
        "sqlite3",
        "mongodb",
        "redis",
        "true",
        "false",
        "none",
        "null",
        "debug",
        "service_account",
        "authorized_user",
        "external_account",
        "utf-8",
    }
)
# Nomi sensibili, elenco unico per il filtro d'uscita (chiavi dei JSON nei file
# sensibili) e per il gate dei connettori (`hub.tool_call_detail`). Un nome lo e'
# se lo e' una sua parte: vedi `is_sensitive_name`.
CHIAVI_SENSIBILI = frozenset(
    {
        "password",
        "passwd",
        "passphrase",
        "pwd",
        "pass",
        "pin",
        "token",
        "secret",
        "segret",
        "segreto",
        "key",
        "apikey",
        "auth",
        "authorization",
        "credential",
        "cookie",
        "jwt",
        "bearer",
        "session",
        "private",
        "signature",
        "oauth",
        "authentication",
    }
)
# Radici lunghe cercate come prefisso o suffisso dei nomi composti senza
# separatori (`accesstoken`, `clientsecret`, `xapikey`, `dbpwd`); quelle corte
# (`key`, `auth`, `pass`) no, altrimenti `keyword`, `author` e `passaggio` sparirebbero.
RADICI_SENSIBILI = (
    "token",
    "secret",
    "password",
    "passwd",
    "pwd",
    "credential",
    "cookie",
    "apikey",
    "privatekey",
    "accesskey",
    "passphrase",
)
# Un nome che finisce in `key` (`encryptionkey`, `sshkey`) e' sensibile, salvo
# queste parole innocue; `keyword` e `keyboard` restano visibili (prefisso).
PAROLE_INNOCUE = frozenset({"monkey", "turkey", "donkey", "hockey", "jockey", "whiskey"})
# Nelle chiavi dei JSON sensibili una radice di almeno tanti caratteri conta anche
# in mezzo al nome; `pwd` no, e' troppo corta.
MIN_RADICE_INTERNA = 5
_PARTI_DEL_NOME = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
MAX_PROFONDITA = 64  # oltre, `map_strings` mette `[riservato]`: niente ricorsione infinita
# Nelle righe senza `=` o `:` (formato `.netrc`) si prende solo la parola dopo queste.
PAROLE_SEGRETE = ("password", "passwd", "token", "secret")
MIN_SEGMENTO_URL = 16  # un pezzo di percorso cosi' lungo in un URL e' un segreto (webhook)

PLANCIA = Path(__file__).resolve().parents[1]
_SEPARATORI = re.compile(r"[=:\s]")
# Base64 (anche URL-safe, come le chiavi Fernet) con `=` o `==` di padding in coda:
# non e' una riga `chiave=valore`.
_BASE64_CON_PADDING = re.compile(r"[A-Za-z0-9+/_-]{%d,}={1,2}$" % MIN_VALORE)


class EgressError(RuntimeError):
    """Il filtro d'uscita non puo' leggere i segreti: l'invio non parte."""


_lock = threading.Lock()
_store: Any = None
_roots: Callable[[], Iterable[Any]] = lambda: [PLANCIA]  # noqa: E731
_data_dir: Path = PLANCIA / "data"
_cache_paths: tuple[float, tuple[str, ...], list[Path]] | None = None
_cache_valori: dict[str, tuple[int, int, frozenset[str]]] = {}
_cache_letterali: tuple[float, int, str, frozenset[str]] | None = None
_cache_pii: tuple[float, int, bool] | None = None
_avviso_senza_archivio = False


def configure(
    store: Any = None,
    roots: Callable[[], Iterable[Any]] | None = None,
    data_dir: str | Path | None = None,
) -> None:
    """Aggancia archivio, radici note e cartella `data/`. Senza argomenti: i valori di base."""
    global _store, _roots, _data_dir, _avviso_senza_archivio
    with _lock:
        _store = store
        _roots = roots or (lambda: [PLANCIA])
        _data_dir = Path(data_dir) if data_dir else PLANCIA / "data"
        _avviso_senza_archivio = False
    refresh()


def refresh() -> None:
    """Dimentica file sensibili e valori letterali: il prossimo invio rilegge tutto.

    Va chiamata quando cambia un segreto (vault, impostazioni); senza, il valore
    nuovo entra nel filtro entro `CACHE_SECONDI`.
    """
    global _cache_paths, _cache_letterali, _cache_pii
    with _lock:
        _cache_paths = None
        _cache_letterali = None
        _cache_pii = None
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


def _sensitive_paths(radici: tuple[str, ...], data_dir: Path) -> list[Path]:
    global _cache_paths
    now = time.monotonic()
    plancia_data = os.path.normcase(str(Path(data_dir).resolve()))
    chiave = radici + (plancia_data,)
    with _lock:
        cached = _cache_paths
        if cached and cached[1] == chiave and now - cached[0] < CACHE_SECONDI:
            return cached[2]
    found: list[Path] = []
    seen = 0
    for radice in radici:
        if not os.path.isdir(radice):
            continue
        for d, dirs, names in os.walk(radice):
            dirs[:] = [
                x
                for x in dirs
                if x not in SALTATE and os.path.normcase(os.path.join(d, x)) != plancia_data
            ]
            seen += len(names)
            found.extend(Path(d) / n for n in names if files.is_sensitive(n))
            if seen > MAX_FILE_VISTI:
                LOG.warning("filtro d'uscita: %s ha troppi file, guardati i primi", radice)
                break
    with _lock:
        _cache_paths = (now, chiave, found)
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


def _parte_sensibile(part: str) -> bool:
    for word in (part, part.rstrip("s")):
        if word in CHIAVI_SENSIBILI:
            return True
        if any(word.startswith(root) or word.endswith(root) for root in RADICI_SENSIBILI):
            return True
        if word.endswith("key") and word not in PAROLE_INNOCUE:
            return True
    return False


def is_sensitive_name(name: Any) -> bool:
    """Vero se il nome intero o una sua parte e' sensibile (elenco unico).

    Parti: separate da `_`, `-`, `.`, spazi e camelCase (`apiKey`, `X-Auth-Token`),
    in minuscolo; un plurale in `s` conta come il singolare. I composti senza
    separatori si prendono con `RADICI_SENSIBILI`. `author` o `keyword` non lo sono.
    Un nome vuoto o non testuale non lo e'.
    """
    if not isinstance(name, str) or not name:
        return False
    parts = [name.lower()] + [p.lower() for p in _PARTI_DEL_NOME.findall(name)]
    return any(_parte_sensibile(p) for p in parts)


def map_strings(value: Any, fn: Callable[[str], str], skip: Iterable[str] = ()) -> Any:
    """Copia di `value` con `fn` su ogni stringa (dict, liste, tuple diventano liste).

    Le chiavi dei dict restano; i valori sotto le chiavi di `skip` (per esempio
    `image`, i dati base64 di un allegato) restano come sono. Oltre
    `MAX_PROFONDITA` livelli il resto diventa `[riservato]`: si toglie, mai si
    lascia passare senza filtro.
    """
    return _map(value, fn, frozenset(skip), 0)


def _map(value: Any, fn: Callable[[str], str], skip: frozenset, depth: int) -> Any:
    if isinstance(value, str):
        return fn(value)
    if not isinstance(value, (dict, list, tuple)):
        return value
    if depth >= MAX_PROFONDITA:
        return RISERVATO
    if isinstance(value, dict):
        return {k: v if k in skip else _map(v, fn, skip, depth + 1) for k, v in value.items()}
    return [_map(v, fn, skip, depth + 1) for v in value]


def _chiave_json_sensibile(name: str) -> bool:
    """Per le chiavi dei JSON dei file sensibili si e' piu' larghi di `is_sensitive_name`:
    una radice lunga anche in mezzo al nome (`mysecretvalue`, `dbpasswordprod`) basta.
    """
    low = name.lower()
    return is_sensitive_name(name) or any(
        root in low for root in RADICI_SENSIBILI if len(root) >= MIN_RADICE_INTERNA
    )


def _json_values(value: Any, sensibile: bool = False) -> Iterable[str]:
    """Le stringhe che stanno sotto una chiave sensibile, a qualunque profondita'."""
    if isinstance(value, str):
        if sensibile:
            yield value
            yield from value.splitlines()
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _json_values(v, sensibile or _chiave_json_sensibile(str(k)))
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _json_values(v, sensibile)


def _url_values(value: str) -> set[str] | None:
    """None se `value` non e' un URL; se lo e', i pezzi da togliere (vuoto: nessuno)."""
    if any(c.isspace() for c in value):
        return None
    try:
        parts = urlsplit(value)
        password = parts.password
    except ValueError:
        return None
    if not parts.scheme or not parts.netloc:
        return None
    out: set[str] = set()
    if password:
        out.update((value, password))
    elif (
        parts.query
        or parts.fragment
        or any(len(s) >= MIN_SEGMENTO_URL for s in parts.path.split("/"))
    ):
        out.add(value)
    return out


def _valori(raw: str) -> set[str]:
    """Il valore pulito, se puo' essere un segreto: niente valori comuni, niente URL puliti."""
    value = _pulito(raw)
    if len(value) < MIN_VALORE or value.lower() in VALORI_COMUNI:
        return set()
    url = _url_values(value)
    if url is not None:
        return {u for u in url if len(u) >= MIN_VALORE}
    return {value}


def _dopo_parole(words: list[str]) -> set[str]:
    """Formato `.netrc`: la parola dopo `password`, `token`..."""
    out: set[str] = set()
    for i, word in enumerate(words[:-1]):
        if word.lower() in PAROLE_SEGRETE:
            out |= _valori(words[i + 1])
    return out


def _valore_della_riga(line: str) -> str:
    """Il valore di `chiave=valore` o `chiave: valore` (separatore della chiave)."""
    eq = line.find("=")
    if eq >= 0 and not any(c.isspace() for c in line[:eq].strip()):
        return line[eq + 1 :]
    col = line.find(":")
    return line[col + 1 :] if col >= 0 else line[eq + 1 :]


def _file_di_chiave(path: Path) -> bool:
    """Chiavi e certificati (`*.key`, `*.pem`, `id_rsa`...): file senza struttura `chiave=valore`."""
    name = path.name.lower().rstrip(". ")
    return name.startswith(files.SENSIBILI_PREFISSI) or name.endswith(files.SENSIBILI_SUFFISSI)


def values_from_text(text: str, intere: bool = False) -> set[str]:
    """I valori da togliere che un file sensibile porta (regole della spec 7.4).

    JSON: solo i valori delle chiavi sensibili (`is_sensitive_name`). Righe di testo:
    commenti saltati, il valore dopo `=` o `:`, righe senza separatori intere,
    corpi PEM riga per riga; mai i valori comuni (`VALORI_COMUNI`) ne' gli URL
    senza credenziali, segmenti lunghi o query. Una riga base64 col padding `=`
    in coda vale intera; con `intere` (file di chiave) ogni riga non vuota vale intera.
    """
    out: set[str] = set()
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, (dict, list)):
        for v in _json_values(data):
            out |= _valori(v)
        return out
    in_pem = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("-----"):
            in_pem = "BEGIN" in line
            continue
        if in_pem or intere or _BASE64_CON_PADDING.match(line):
            if len(line) >= MIN_VALORE:
                out.add(line)
            continue
        if line.startswith(("#", ";")) or (line.startswith("[") and line.endswith("]")):
            continue
        url = _url_values(line)
        if url is not None:
            out |= url
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if _SEPARATORI.search(line) is None:
            out |= _valori(line)
            continue
        if "=" in line or ":" in line:
            value = _valore_della_riga(line)
            out |= _valori(value)
            out |= _dopo_parole(value.split())
            continue
        out |= _dopo_parole(line.split())
    return out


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
    values = frozenset(values_from_text(_read(path), intere=_file_di_chiave(path)))
    with _lock:
        _cache_valori[key] = (st.st_mtime_ns, st.st_size, values)
    return values


def _read_literals(store: Any, data_dir: Path) -> set[str]:
    from . import store as archivio  # importazione tardiva: niente giri

    out: set[str] = set()
    for name in FILE_DATI:
        content = _read(data_dir / name).strip()
        out.add(content)
        out.update(line.strip() for line in content.splitlines())
    for name in FILE_SIGILLATI:
        content = _read(data_dir / name).strip()
        if content:
            out.add(content)
            out.add(archivio.unseal(content).strip())
    if store is not None:
        out.update(_strings(list(store.credential_secrets().values())))
        for key in IMPOSTAZIONI_SEGRETE:
            out.update(_strings(store.setting(key)))
    return {v.strip() for v in out if v and len(v.strip()) >= MIN_LETTERALE}


def _literal_values(store: Any, data_dir: Path) -> frozenset[str]:
    """Valori letterali (vault, impostazioni, file di `data/`), validi `CACHE_SECONDI`.

    La cache evita `unseal` (DPAPI) e letture dell'archivio a ogni invio. Qualunque
    guasto nella lettura ferma l'invio con `EgressError`.
    """
    global _cache_letterali, _avviso_senza_archivio
    now = time.monotonic()
    chiave = (id(store), str(data_dir))
    with _lock:
        cached = _cache_letterali
        if cached and cached[1:3] == chiave and now - cached[0] < CACHE_SECONDI:
            return cached[3]
        avvisa = store is None and not _avviso_senza_archivio
        if avvisa:
            _avviso_senza_archivio = True
    if avvisa:
        LOG.warning("filtro d'uscita senza archivio: le chiavi salvate non sono nel filtro")
    try:
        values = frozenset(_read_literals(store, data_dir))
    except Exception as exc:  # noqa: BLE001 - qualunque guasto ferma l'invio
        LOG.error("filtro d'uscita: lettura dei segreti non riuscita (%s)", type(exc).__name__)
        raise EgressError(
            "il filtro d'uscita non riesce a leggere le chiavi salvate: invio fermato"
        ) from exc
    with _lock:
        _cache_letterali = (now, chiave[0], chiave[1], values)
    return values


def secrets() -> set[str]:
    """Tutti i valori che non devono uscire (per i test e per i controlli)."""
    with _lock:
        store, data_dir = _store, _data_dir
    values = set(_literal_values(store, data_dir))
    try:
        for path in _sensitive_paths(_radici(), data_dir):
            values.update(_file_values(path))
    except Exception as exc:  # noqa: BLE001 - radici o file illeggibili fermano l'invio
        LOG.error(
            "filtro d'uscita: lettura dei file riservati non riuscita (%s)", type(exc).__name__
        )
        raise EgressError(
            "il filtro d'uscita non riesce a leggere i file riservati del progetto: invio fermato"
        ) from exc
    return values


def redazione_pii() -> bool:
    """La manopola `redazione_pii` dell'archivio, valida `CACHE_SECONDI`.

    Senza archivio e' spenta. Un guasto nella lettura ferma l'invio con `EgressError`.
    """
    global _cache_pii
    now = time.monotonic()
    with _lock:
        store = _store
        cached = _cache_pii
        if cached and cached[1] == id(store) and now - cached[0] < CACHE_SECONDI:
            return cached[2]
    if store is None:
        return False
    try:
        from . import permissions  # import tardivo: permissions importa egress

        acceso = bool(permissions.setting(store, "redazione_pii"))
    except Exception as exc:  # noqa: BLE001 - qualunque guasto ferma l'invio
        LOG.error("filtro d'uscita: lettura di redazione_pii non riuscita (%s)", type(exc).__name__)
        raise EgressError(
            "il filtro d'uscita non riesce a leggere le impostazioni: invio fermato"
        ) from exc
    with _lock:
        _cache_pii = (now, id(store), acceso)
    return acceso


def outbound(text: str | None, dest: str | None) -> str:
    """Il testo pronto per uscire verso `dest`: segreti tolti, poi le credenziali riconoscibili.

    Con `redazione_pii` accesa si mascherano anche i dati personali
    e gli esadecimali (`guardrails.redact_personal`); esce intero solo il digest
    sha256 etichettato (`sha256: <digest>`), che serve a `scrivi_file`.
    """
    if not text:
        return ""
    values = secrets()
    pii = redazione_pii()
    removed = 0
    out = text
    if values:
        pattern = re.compile("|".join(re.escape(v) for v in sorted(values, key=len, reverse=True)))

        def _sub(match: re.Match[str]) -> str:
            nonlocal removed
            removed += len(match.group(0).encode("utf-8"))
            return RISERVATO

        out = pattern.sub(_sub, out)
    out = guardrails.redact_credentials(out)
    if pii:
        out = guardrails.redact_personal(out)
    if removed:
        LOG.info("uscita verso %s: %d byte riservati tolti", dest or "?", removed)
    return out
