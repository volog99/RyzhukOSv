"""Client puro verso il Ryzhuk Assistant Service (T-014/AS-2).

Nessuna logica dell'assistente vive qui (ADR-077): questo modulo legge il
token del proprietario, lo aggiunge come Bearer e inoltra la richiesta verso
`http://127.0.0.1:{RYZHUK_ASSISTANT_PORT o 8802}/v1/assistant/<resto>`. Il
browser non vede mai quel token: lo vede solo questo processo, e non lo logga
mai. Le intestazioni di origine (`X-Ryzhuk-Origin-Type`/`-Channel`) sono
l'interfaccia comune col servizio T-013: non cambiarle senza coordinarsi con
quella sessione.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Iterator

import httpx

DEFAULT_PORT = 8802
TOKEN_FILENAME = "owner.token"
PEER_TOKEN_FILENAME = "ryzhuk_os_peer.token"
PREFIX = "/v1/assistant/"

# Origine di ogni richiesta inoltrata dal pannello: e' sempre il proprietario
# che preme un pulsante nella plancia di Ryzhuk OS (rz.data.action_origin,
# RFC-008 D2/D3).
ORIGIN_TYPE = "owner_command"
ORIGIN_CHANNEL = "ryzhuk_os_panel_token"

# Oltre questo tempo il servizio non e' "lento", e' offline (D7): il pannello
# deve degradare invece di restare a caricare all'infinito.
CONNECT_TIMEOUT = 3.0


class AssistantOffline(Exception):
    """Il servizio non risponde in tempo: rete assente, processo fermo, timeout."""


class AssistantNotConfigured(Exception):
    """Nessun token del proprietario trovato (owner.token assente o illeggibile)."""


class InvalidPath(Exception):
    """Il <resto> non e' un percorso valido sotto /v1/assistant/: mai inoltrato.

    Sollevata PRIMA di contattare il servizio (revisione del Director,
    2026-09-27): un path traversal come `../../secret-escape` non deve mai
    raggiungere l'assistente, nemmeno come richiesta rifiutata da lui."""


def assistant_port() -> int:
    """La porta del servizio (variabile RYZHUK_ASSISTANT_PORT, default 8802)."""
    raw = os.environ.get("RYZHUK_ASSISTANT_PORT", "").strip()
    if not raw:
        return DEFAULT_PORT
    try:
        return int(raw)
    except ValueError:
        return DEFAULT_PORT


def _data_dir() -> Path | None:
    """La cartella dati dell'assistente: `RYZHUK_ASSISTANT_DATA`, altrimenti
    `%LOCALAPPDATA%\\RyzhukAssistant`. Nessuna delle due -> nessuna cartella."""
    custom = os.environ.get("RYZHUK_ASSISTANT_DATA", "").strip()
    if custom:
        return Path(custom)
    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    if local_appdata:
        return Path(local_appdata) / "RyzhukAssistant"
    return None


def data_dir() -> Path | None:
    """Accesso pubblico alla stessa risoluzione di `_data_dir()` (T-017).

    L'adattatore Ryzhuk OS -> Assistant (`assistant_adapter.py`) deve scrivere
    il proprio token peer nella STESSA cartella che questo modulo legge:
    riusa questa funzione invece di duplicare la logica di risoluzione."""
    return _data_dir()


# -- decifratura DPAPI (solo Windows) --------------------------------------
#
# Import e funzione sotto un `if sys.platform == "win32":` a livello di modulo:
# e' l'idioma che mypy riconosce per il codice specifico di piattaforma, cosi'
# un run normale (Linux/CI) controlla solo il ramo `else` e un run con
# `--platform win32` controlla solo quello Windows - nessuno dei due vede mai
# l'altro come codice raggiungibile, quindi entrambi passano puliti.
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _DataBlob(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    def _decrypt_dpapi(raw: bytes) -> str:
        """Decifra `raw` con CryptUnprotectData (DPAPI, ambito utente corrente)."""
        buf_in = ctypes.create_string_buffer(raw, len(raw))
        blob_in = _DataBlob(
            len(raw), ctypes.cast(buf_in, ctypes.POINTER(ctypes.c_char))
        )
        blob_out = _DataBlob()
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
        )
        if not ok:
            raise AssistantNotConfigured(
                "owner.token non decifrabile (DPAPI CurrentUser)"
            )
        try:
            return (
                ctypes.string_at(blob_out.pbData, blob_out.cbData)
                .decode("utf-8")
                .strip()
            )
        finally:
            kernel32.LocalFree(blob_out.pbData)

    def _encrypt_dpapi(plain: str) -> bytes:
        """Cifra `plain` con CryptProtectData (DPAPI, ambito utente corrente).

        Simmetrica a `_decrypt_dpapi`: qui e' Ryzhuk OS a scrivere un segreto
        (il token peer, T-017) per l'Assistant Service, invece di leggerne uno
        suo come nel resto del modulo."""
        data = plain.encode("utf-8")
        buf_in = ctypes.create_string_buffer(data, len(data))
        blob_in = _DataBlob(
            len(data), ctypes.cast(buf_in, ctypes.POINTER(ctypes.c_char))
        )
        blob_out = _DataBlob()
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        ok = crypt32.CryptProtectData(
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
        )
        if not ok:
            raise OSError("DPAPI CryptProtectData ha fallito: token peer non scritto")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            kernel32.LocalFree(blob_out.pbData)

else:

    def _decrypt_dpapi(
        raw: bytes,
    ) -> str:  # pragma: no cover - mai chiamata fuori Windows
        raise AssistantNotConfigured(
            "la decifratura DPAPI e' disponibile solo su Windows"
        )

    def _encrypt_dpapi(
        plain: str,
    ) -> bytes:  # pragma: no cover - mai chiamata fuori Windows
        raise AssistantNotConfigured(
            "la cifratura DPAPI e' disponibile solo su Windows"
        )


def owner_token() -> str:
    """Il token del proprietario. Non va mai loggato ne' incluso in un errore.

    Solleva `AssistantNotConfigured` se manca la cartella dati o il file.
    """
    data_dir = _data_dir()
    if data_dir is None:
        raise AssistantNotConfigured(
            "nessuna cartella dati dell'assistente configurata"
        )
    token_file = data_dir / TOKEN_FILENAME
    if not token_file.is_file():
        raise AssistantNotConfigured("owner.token non trovato")
    raw = token_file.read_bytes()
    if not raw:
        raise AssistantNotConfigured("owner.token vuoto")
    if sys.platform == "win32":
        return _decrypt_dpapi(raw)
    return raw.decode("utf-8").strip()


def write_peer_token_for_assistant(token: str) -> None:
    """Scrive il token peer di Ryzhuk OS nella cartella dati dell'Assistant (T-017).

    Direzione opposta a `owner_token()`: qui e' Ryzhuk OS che lascia un segreto
    suo per l'Assistant Service, nella stessa cartella (`data_dir()`, riusata,
    non duplicata) e con la stessa protezione — DPAPI su Windows, permessi
    0600 altrove. Nessuna cartella dati configurata (`RYZHUK_ASSISTANT_DATA` e
    `LOCALAPPDATA` entrambe assenti) -> non fa nulla: un degrado silenzioso
    (D7), mai un avvio che fallisce perche' l'Assistant non e' ancora
    installato su questa macchina. Il token non viene mai loggato ne' incluso
    in un errore."""
    target = data_dir()
    if target is None:
        return
    target.mkdir(parents=True, exist_ok=True)
    path = target / PEER_TOKEN_FILENAME
    if sys.platform == "win32":
        path.write_bytes(_encrypt_dpapi(token))
        return
    path.write_text(token, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass  # filesystem che non supporta i permessi POSIX: nessun errore bloccante


def _origin_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "X-Ryzhuk-Origin-Type": ORIGIN_TYPE,
        "X-Ryzhuk-Origin-Channel": ORIGIN_CHANNEL,
    }


# Un segmento valido e' fatto solo di caratteri "non furbi": niente separatori,
# niente encoding, niente spazi. Volutamente restrittivo (allow-list, non
# deny-list) - qualunque cosa il servizio Assistant esponga in futuro deve
# comunque essere fatta di segmenti cosi'. ":" e' ammesso (T-015/AS-3,
# Neural Core): gli id del grafo unificato sono "tipo:id" (es. "model:llama3",
# "os:ryzhuk_os"), e GET/POST /nodes/{id}[/actions/{action}] li passano cosi'
# come sono nell'URL - senza ":" ogni chiamata del pannello a un nodo reale
# fallirebbe con InvalidPath prima ancora di raggiungere l'Assistant. Non
# riapre alcun rischio di traversal: ":" non e' un separatore di percorso qui
# (il risultato resta un segmento HTTP inoltrato cosi' com'e', mai un percorso
# di filesystem), e resta comunque negato ogni "..", "/", "\\" o encoding di
# separatore (controlli separati sopra e sotto).
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._~:-]+$")

# Sotto-stringhe vietate ovunque nel <resto>, indipendentemente dai segmenti:
# encoding percentuale dei separatori (anche maiuscolo), lo schema di un URL
# assoluto, il separatore Windows. Un controllo a stringa, non solo a
# segmento, perche' "%2e%2e" non contiene "/" ma decodifica a "..".
_FORBIDDEN_SUBSTRINGS = ("://", "\\", "//", "%2e", "%2f", "%5c")


def _validate_sub_path(sub_path: str) -> str:
    """Il <resto> della richiesta, validato come sequenza di segmenti sicuri.

    Solleva `InvalidPath` per qualunque cosa che non sia ovviamente un
    percorso letterale sotto `/v1/assistant/`: niente `.`/`..`, niente
    separatori diversi da `/`, niente encoding percentuale dei separatori
    (in nessuna capitalizzazione), niente caratteri di controllo. Non tocca
    mai il servizio per decidere questo: e' puro controllo di stringa.
    """
    candidate = sub_path.strip("/")
    if not candidate:
        raise InvalidPath("percorso vuoto")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in candidate):
        raise InvalidPath("carattere di controllo nel percorso")
    lowered = candidate.lower()
    for forbidden in _FORBIDDEN_SUBSTRINGS:
        if forbidden in lowered:
            raise InvalidPath(f"sotto-stringa vietata nel percorso: {forbidden!r}")
    segments = candidate.split("/")
    for segment in segments:
        if segment in ("", ".", ".."):
            raise InvalidPath(f"segmento non valido nel percorso: {segment!r}")
        if not _SEGMENT_RE.match(segment):
            raise InvalidPath(f"segmento non valido nel percorso: {segment!r}")
    return "/".join(segments)


def _base_url(sub_path: str) -> str:
    validated = _validate_sub_path(sub_path)
    path = f"{PREFIX}{validated}"
    if not path.startswith(PREFIX):
        raise InvalidPath("il percorso finale non inizia con /v1/assistant/")
    return f"http://127.0.0.1:{assistant_port()}{path}"


def forward(
    method: str,
    sub_path: str,
    payload: bytes | None = None,
    query: dict[str, list[str]] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """Inoltra una richiesta non in streaming a `/v1/assistant/<sub_path>`.

    Ritorna `(status, headers, corpo)`. Solleva `InvalidPath` se `sub_path` non
    e' un percorso letterale sicuro (controllato PRIMA di leggere il token o
    toccare la rete), `AssistantNotConfigured` se manca il token,
    `AssistantOffline` se il servizio non risponde in tempo. Non bufferizza
    nulla di piu' del necessario: il corpo qui e' comunque l'intera risposta
    JSON, mai uno stream (per quello c'e' `open_event_stream`).
    """
    url = _base_url(sub_path)
    token = owner_token()
    headers = _origin_headers(token)
    headers["Accept"] = "application/json"
    if payload is not None:
        headers["Content-Type"] = "application/json"
    try:
        response = httpx.request(
            method,
            url,
            headers=headers,
            content=payload,
            params=query or None,
            timeout=CONNECT_TIMEOUT,
        )
    except httpx.HTTPError as error:
        raise AssistantOffline(str(error)) from error
    return response.status_code, dict(response.headers), response.content


class EventStream:
    """Uno stream SSE gia' aperto verso il servizio Assistant."""

    def __init__(self, client: httpx.Client, response: httpx.Response) -> None:
        self._client = client
        self._response = response

    def lines(self) -> Iterator[bytes]:
        """Le righe del corpo SSE, cosi' come arrivano - mai l'intero flusso in
        un colpo solo. Ogni riga (inclusa quella vuota di separazione fra
        eventi) e' incapsulata di nuovo con un '\\n' finale."""
        try:
            for line in self._response.iter_lines():
                yield (line + "\n").encode("utf-8")
        except httpx.HTTPError:
            return
        finally:
            self.close()

    def close(self) -> None:
        self._response.close()
        self._client.close()


def open_event_stream(sub_path: str = "events") -> EventStream:
    """Apre lo stream SSE verso `/v1/assistant/<sub_path>`.

    Le eccezioni (`InvalidPath`/`AssistantNotConfigured`/`AssistantOffline`)
    arrivano PRIMA di restituire qualunque cosa: chi chiama puo' ancora
    rispondere con lo status corretto (400/503) invece di aver gia' scritto
    le intestazioni SSE.
    """
    url = _base_url(sub_path)
    token = owner_token()
    headers = _origin_headers(token)
    headers["Accept"] = "text/event-stream"
    # Timeout di sola connessione: una volta aperto, lo stream resta in vita
    # finche' il client lo tiene aperto (nessun timeout di lettura, D7).
    client = httpx.Client(timeout=httpx.Timeout(CONNECT_TIMEOUT, read=None))
    try:
        request = client.build_request("GET", url, headers=headers)
        response = client.send(request, stream=True)
    except httpx.HTTPError as error:
        client.close()
        raise AssistantOffline(str(error)) from error
    if response.status_code != 200:
        response.close()
        client.close()
        raise AssistantOffline(f"stream rifiutato con status {
                response.status_code}")
    return EventStream(client, response)
