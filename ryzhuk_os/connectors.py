"""I connettori: server MCP che gli agenti possono usare come strumenti.

Un server MCP e' un programma che espone degli strumenti — leggere un file,
interrogare un database, aprire una pagina — e li descrive da solo. Chi li
chiama non deve sapere niente di quel programma: chiede l'elenco, legge le
descrizioni, chiama per nome. E' il motivo per cui questo modulo esiste:
qualunque connettore tu abbia gia' configurato altrove lo usi anche qui, senza
scrivere una riga di codice per ciascuno.

Il protocollo ha cambiato forma. Fino alla revisione 2025-11-25 il client apriva
una sessione con `initialize`; dalla 2026-07-28 non c'e' piu' handshake e ogni
richiesta porta con se' versione e capacita' nel campo `_meta`. I server in giro
sono ancora quasi tutti della prima specie, quindi qui si parlano entrambe le
lingue: si sonda con `server/discover`, e se la risposta non e' quella di un
server moderno si torna a `initialize`. L'esito si tiene in mente finche' il
processo vive, perche' l'era e' una proprieta' del server, non della richiesta.

Trasporto stdio: JSON-RPC, un messaggio per riga.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading

import httpx

from . import egress
from .tools import split_command

VERSION = "2026-07-28"  # quella che chiediamo per prima
LEGACY_VERSION = "2025-06-18"  # quella con cui ripieghiamo
CLIENT = {"name": "Ryzhuk OS", "version": "1.2.0"}
CAPABILITIES: dict = {}  # non offriamo sampling ne' roots: siamo un client sobrio

START_TIMEOUT = 20.0  # secondi per avviare e farsi dare l'elenco
CALL_TIMEOUT = 60.0  # secondi per una singola chiamata
OUTPUT_LIMIT = 4000  # caratteri di risultato riportati all'agente

REGISTRY: dict[str, "Connector"] = {}
REGISTRY_LOCK = threading.Lock()


class ConnectorError(RuntimeError):
    """Qualcosa che l'operatore deve leggere: un comando, un server, uno strumento."""


def _meta() -> dict:
    """I campi che ogni richiesta moderna deve portare con se'."""
    return {
        "io.modelcontextprotocol/protocolVersion": VERSION,
        "io.modelcontextprotocol/clientInfo": CLIENT,
        "io.modelcontextprotocol/clientCapabilities": CAPABILITIES,
    }


# Chiavi del protocollo MCP in cima a `params`: non sono contenuto e restano com'erano.
PROTOCOL_KEYS = frozenset({"_meta", "protocolVersion", "capabilities", "clientInfo"})


def _clean_params(params, clean):
    """`params` con le stringhe di contenuto filtrate (criterio 28): argomenti,
    nomi, indirizzi. Solo le chiavi del protocollo al primo livello restano."""
    if not isinstance(params, dict):
        return egress.map_strings(params, clean)
    return {
        key: value if key in PROTOCOL_KEYS else egress.map_strings(value, clean)
        for key, value in params.items()
    }


def text_of(result: dict) -> str:
    """Il risultato di uno strumento come lo legge un agente: testo e basta."""
    parts = []
    for block in result.get("content") or []:
        if not isinstance(block, dict):
            continue
        kind = block.get("type")
        if kind == "text":
            parts.append(block.get("text") or "")
        elif kind == "resource_link":
            parts.append(f"[risorsa] {block.get('uri')} — {block.get('name') or ''}")
        elif kind == "resource":
            inner = block.get("resource") or {}
            parts.append(inner.get("text") or f"[risorsa] {inner.get('uri')}")
        else:
            parts.append(f"[{kind}: contenuto non testuale, non riportato]")
    if not parts and result.get("structuredContent") is not None:
        parts.append(json.dumps(result["structuredContent"], ensure_ascii=False))
    return "\n".join(p for p in parts if p).strip()


class Connector:
    """Un server MCP acceso, con i suoi strumenti."""

    def __init__(self, name: str, command: str, env: dict | None = None, cwd: str = "") -> None:
        self.name = name
        self.command = command
        self.env = dict(env or {})
        self.cwd = cwd
        self.process: subprocess.Popen | None = None
        self.modern = True
        self.tools: list[dict] = []
        self.error = ""
        self._id = 0
        self._replies: "queue.Queue[dict]" = queue.Queue()
        self._lock = threading.Lock()

    # -- processo ------------------------------------------------------

    def start(self) -> None:
        if self.process and self.process.poll() is None:
            return
        parts = split_command(self.command)
        if not parts:
            raise ConnectorError(f"il connettore {self.name} non ha un comando")
        if sys.platform.startswith("win"):
            parts = ["cmd", "/c"] + parts
        environment = {**os.environ, **self.env}
        try:
            self.process = subprocess.Popen(
                parts,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                cwd=self.cwd or None,
                env=environment,
            )
        except OSError as error:
            raise ConnectorError(f"{self.name} non parte: {error}") from None
        threading.Thread(target=self._read_forever, daemon=True).start()

    def _read_forever(self) -> None:
        process = self.process
        if not process or not process.stdout:
            return
        for line in process.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                self._replies.put(json.loads(line))
            except json.JSONDecodeError:
                continue  # un server che stampa altro sullo standard output

    def stop(self) -> None:
        process = self.process
        if process is not None:
            if process.poll() is None:
                try:
                    process.terminate()
                    process.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    process.kill()
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
        self.process = None
        self.tools = []

    @property
    def running(self) -> bool:
        return bool(self.process and self.process.poll() is None)

    # -- protocollo ----------------------------------------------------

    def _send(self, message: dict) -> None:
        if not self.process or not self.process.stdin:
            raise ConnectorError(f"{self.name} non e' in ascolto")
        dest = f"connettore {self.name}"
        try:
            if "params" in message:
                clean = _clean_params(message["params"], lambda t: egress.outbound(t, dest))
                message = {**message, "params": clean}
        except egress.EgressError as error:
            raise ConnectorError(f"{self.name}: {error}") from None
        try:
            self.process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            self.process.stdin.flush()
        except OSError as error:
            raise ConnectorError(f"{self.name} ha chiuso: {error}") from None

    def request(
        self, method: str, params: dict | None = None, timeout: float = CALL_TIMEOUT
    ) -> dict:
        """Una richiesta e la sua risposta, saltando quello che non la riguarda."""
        with self._lock:
            self._id += 1
            request_id = self._id
            payload = dict(params or {})
            if self.modern:
                payload["_meta"] = {**payload.get("_meta", {}), **_meta()}
            self._send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "method": method,
                    "params": payload,
                }
            )
            waited = 0.0
            while waited < timeout:
                try:
                    message = self._replies.get(timeout=0.5)
                except queue.Empty:
                    waited += 0.5
                    if not self.running:
                        raise ConnectorError(f"{self.name} si e' fermato")
                    continue
                if message.get("id") != request_id:
                    continue  # notifiche e risposte di altri: non nostre
                if "error" in message:
                    error = message["error"] or {}
                    raise ConnectorError(f"{error.get('code')}: {error.get('message')}")
                return message.get("result") or {}
        raise ConnectorError(f"{self.name} non ha risposto entro {int(timeout)}s")

    def _notify(self, method: str, params: dict | None = None) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def handshake(self) -> None:
        """Capisce con che specie di server ha a che fare, e si presenta.

        Un server moderno risponde a `server/discover`; qualunque altra cosa
        — errore sconosciuto, metodo assente, silenzio — vuol dire che davanti
        c'e' un server della vecchia scuola, che va aperto con `initialize`.
        """
        self.modern = True
        try:
            self.request("server/discover", timeout=6.0)
            return
        except ConnectorError:
            pass
        self.modern = False
        result = self.request(
            "initialize",
            {
                "protocolVersion": LEGACY_VERSION,
                "capabilities": CAPABILITIES,
                "clientInfo": CLIENT,
            },
            timeout=15.0,
        )
        if not result:
            raise ConnectorError(f"{self.name} non si e' presentato")
        self._notify("notifications/initialized")

    def refresh(self) -> list[dict]:
        """L'elenco degli strumenti, chiesto al server stesso."""
        tools, cursor = [], None
        while True:
            params: dict = {"cursor": cursor} if cursor else {}
            result = self.request("tools/list", params, timeout=START_TIMEOUT)
            tools += [t for t in (result.get("tools") or []) if t.get("name")]
            cursor = result.get("nextCursor")
            if not cursor or len(tools) > 200:
                break
        self.tools = tools
        return tools

    def open(self) -> list[dict]:
        """Accende il server, si presenta, si fa dare l'elenco. Una volta sola."""
        if self.running and self.tools:
            return self.tools
        self.error = ""
        try:
            self.start()
            self.handshake()
            return self.refresh()
        except ConnectorError as error:
            self.error = str(error)
            self.stop()
            raise

    def call(self, tool: str, arguments: dict) -> dict:
        """Chiama uno strumento e riporta cosa ha risposto."""
        self.open()
        result = self.request("tools/call", {"name": tool, "arguments": arguments or {}})
        body = text_of(result)
        return {
            "text": body[:OUTPUT_LIMIT],
            "truncated": len(body) > OUTPUT_LIMIT,
            "failed": bool(result.get("isError")),
        }


class HttpConnector:
    """Un server MCP remoto, raggiunto con Streamable HTTP.

    Stessa faccia del `Connector` locale — `open`, `refresh`, `call`, `error` —
    ma niente processo figlio: ogni richiesta JSON-RPC e' un POST e la risposta
    torna nello stesso giro. Le notifiche non hanno risposta, quindi le si manda
    e basta, senza aspettare. E' il trasporto con cui i server ospitati si
    collegano senza installare niente.
    """

    def __init__(self, name: str, url: str, env: dict | None = None) -> None:
        self.name = name
        self.url = (url or "").strip()
        self.env = dict(env or {})
        self.modern = True
        self.tools: list[dict] = []
        self.error = ""
        self._id = 0
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return bool(self.url)

    def _request(
        self, method: str, params: dict | None = None, timeout: float = CALL_TIMEOUT
    ) -> dict:
        with self._lock:
            self._id += 1
            request_id = self._id
        payload = dict(params or {})
        if self.modern:
            payload["_meta"] = {**payload.get("_meta", {}), **_meta()}
        dest = f"connettore {self.name}"
        try:
            payload = _clean_params(payload, lambda t: egress.outbound(t, dest))
        except egress.EgressError as error:
            raise ConnectorError(f"{self.name}: {error}") from None
        body = json.dumps(
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": payload},
            ensure_ascii=False,
        ).encode("utf-8")
        try:
            response = httpx.post(
                self.url,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                },
                timeout=timeout,
            )
        except httpx.HTTPError as error:
            raise ConnectorError(f"{self.name} non risponde: {error}") from None
        if response.status_code >= 400:
            raise ConnectorError(f"{self.name}: HTTP {response.status_code}") from None
        try:
            message = json.loads(response.text)
        except json.JSONDecodeError:
            raise ConnectorError(f"{self.name} ha risposto con testo non JSON") from None
        if "error" in message:
            problem = message.get("error") or {}
            raise ConnectorError(f"{problem.get('code')}: {problem.get('message')}")
        return message.get("result") or {}

    def _notify(self, method: str, params: dict | None = None) -> None:
        try:
            self._request(method, params or {}, timeout=3.0)
        except ConnectorError:
            pass  # una notifica non ha risposta: il fallimento non conta

    def handshake(self) -> None:
        self.modern = True
        try:
            self._request("server/discover", timeout=6.0)
            return
        except ConnectorError:
            pass
        self.modern = False
        result = self._request(
            "initialize",
            {
                "protocolVersion": LEGACY_VERSION,
                "capabilities": CAPABILITIES,
                "clientInfo": CLIENT,
            },
            timeout=15.0,
        )
        if not result:
            raise ConnectorError(f"{self.name} non si e' presentato")
        self._notify("notifications/initialized")

    def refresh(self) -> list[dict]:
        tools, cursor = [], None
        while True:
            params: dict = {"cursor": cursor} if cursor else {}
            result = self._request("tools/list", params, timeout=START_TIMEOUT)
            tools += [t for t in (result.get("tools") or []) if t.get("name")]
            cursor = result.get("nextCursor")
            if not cursor or len(tools) > 200:
                break
        self.tools = tools
        return tools

    def open(self) -> list[dict]:
        if self.running and self.tools:
            return self.tools
        self.error = ""
        try:
            self.handshake()
            return self.refresh()
        except ConnectorError as error:
            self.error = str(error)
            self.tools = []
            raise

    def call(self, tool: str, arguments: dict) -> dict:
        self.open()
        result = self._request("tools/call", {"name": tool, "arguments": arguments or {}})
        body = text_of(result)
        return {
            "text": body[:OUTPUT_LIMIT],
            "truncated": len(body) > OUTPUT_LIMIT,
            "failed": bool(result.get("isError")),
        }

    def stop(self) -> None:
        self.tools = []


# -- il registro: un processo per connettore, condiviso da tutti gli agenti


def get(row: dict) -> "Connector":
    with REGISTRY_LOCK:
        existing = REGISTRY.get(row["name"])
        if existing and _same_as(existing, row):
            return existing
        if existing:
            existing.stop()
        made = _build(row)
        REGISTRY[row["name"]] = made
        return made


def _same_as(existing, row: dict) -> bool:
    """Il registro riusa un connettore solo se la sua configurazione non cambia."""
    return getattr(existing, "command", "") == row.get("command", "") and getattr(
        existing, "url", ""
    ) == row.get("url", "")


def _build(row: dict):
    if (row.get("url") or "").strip():
        return HttpConnector(row["name"], row["url"])
    return Connector(row["name"], row["command"], row.get("env"), row.get("cwd") or "")


def forget(name: str) -> None:
    with REGISTRY_LOCK:
        existing = REGISTRY.pop(name, None)
    if existing:
        existing.stop()


def shutdown() -> None:
    with REGISTRY_LOCK:
        names = list(REGISTRY)
    for name in names:
        forget(name)
