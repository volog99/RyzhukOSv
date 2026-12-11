"""Ryzhuk OS come server MCP: gli agenti e le stanze diventano strumenti.

Ryzhuk OS e' un client MCP (`connectors.py`): parla con server esterni per dare
strumenti ai suoi agenti. Qui fa il giro opposto: espone se stesso come server,
cosi' Claude Desktop, Cursor o un altro Ryzhuk OS possono chiamare i suoi agenti
e le sue stanze come se fossero strumenti qualunque.

Il trasporto e' JSON-RPC 2.0 su HTTP, lo stesso che Ryzhuk OS usa come client
(`HttpConnector`): una richiesta, una risposta nello stesso giro. I metodi
implementati sono quelli che un client manda davvero: `server/discover` e
`initialize` per presentarsi, `tools/list` per l'elenco, `tools/call` per usare
uno strumento. Il contenuto di uno strumento e' un blocco di testo, come lo
legge il client (`text_of`): la risposta torna subito, niente streaming.

Gli strumenti non inventano niente: passano da `store` e `hub`, gli stessi
oggetti di qualunque altra rotta, quindi valgono i permessi, il freno e il
registro esattamente come dalla pagina o dalla chat.
"""

from __future__ import annotations

import json

from . import __version__, external_agent_driver, external_agent_env
from .gate import Denied

VERSION = "2026-07-28"
SERVER_INFO = {"name": "Ryzhuk OS", "version": __version__}


class McpError(RuntimeError):
    """Un errore JSON-RPC da restituire al client, con codice e messaggio."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# Gli strumenti esposti, con lo schema degli argomenti che i client leggono.
# Sono dati, non segreti: li si puo' mostrare a chiunque chieda `tools/list`.
TOOLS: list[dict] = [
    {
        "name": "elenca_agenti",
        "description": "Gli agenti configurati, con nome, ruolo, capacita' e modello.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "elenca_stanze",
        "description": "Le stanze configurate, con nome, modalita' e membri.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "invia_a_agente",
        "description": "Scrive a un agente e torna la sua risposta, subito.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "agente": {"type": "string", "description": "nome o id dell'agente"},
                "testo": {"type": "string", "description": "cosa chiedergli"},
            },
            "required": ["agente", "testo"],
        },
    },
    {
        "name": "scrivi_in_stanza",
        "description": "Scrive un messaggio in una stanza, come farebbe l'operatore.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stanza": {"type": "string", "description": "nome o id della stanza"},
                "testo": {"type": "string", "description": "cosa scrivere"},
            },
            "required": ["stanza", "testo"],
        },
    },
    {
        "name": "cerca_conversazioni",
        "description": "Cerca una frase in tutte le conversazioni salvate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "le parole da cercare"},
                "limite": {
                    "type": "integer",
                    "description": "quanti risultati (default 10)",
                },
            },
            "required": ["query"],
        },
    },
]


def tools_list() -> list[dict]:
    """L'elenco degli strumenti, copiato per non lasciar toccare l'originale."""
    return [dict(tool) for tool in TOOLS]


def _tool_named(name: str) -> dict | None:
    for tool in TOOLS:
        if tool["name"] == name:
            return tool
    return None


def _find_agent(store, wanted: str):
    """Un agente per id o per nome, senza distinzione fra maiuscole."""
    wanted = (wanted or "").strip()
    if not wanted:
        return None
    agent = store.agent(wanted)
    if agent:
        return agent
    low = wanted.lower()
    return next((a for a in store.agents() if a["name"].lower() == low), None)


def _find_room(store, wanted: str):
    """Una stanza per id o per nome, senza distinzione fra maiuscole."""
    wanted = (wanted or "").strip()
    if not wanted:
        return None
    room = store.room(wanted)
    if room:
        return room
    low = wanted.lower()
    return next((r for r in store.rooms() if r["name"].lower() == low), None)


def describe_agents(store) -> str:
    """Un elenco leggibile degli agenti, pronto per essere letto da un modello."""
    agents = store.agents()
    if not agents:
        return "nessun agente configurato"
    lines = []
    for agent in agents:
        role = (agent.get("role") or "").strip() or "nessun ruolo"
        model = agent.get("model") or ""
        kind = agent.get("kind") or "api"
        capabilities = ", ".join(agent.get("capabilities") or []) or "nessuna"
        line = f"- {agent['name']} (id {agent['id']}): {role}"
        if kind == "api" and model:
            line += f" — modello {model}"
        line += f" — capacita': {capabilities}"
        if not agent.get("enabled"):
            line += " — SPENTO"
        lines.append(line)
    return "\n".join(lines)


def describe_rooms(store) -> str:
    """Un elenco leggibile delle stanze, con i loro membri."""
    rooms = store.rooms()
    if not rooms:
        return "nessuna stanza configurata"
    lines = []
    for room in rooms:
        members = ", ".join(room.get("members") or []) or "nessuno"
        lines.append(
            f"- {room['name']} (id {room['id']}): modalita'"
            f" {room.get('mode') or 'manuale'} — membri: {members}"
        )
    return "\n".join(lines)


def call_tool(store, hub, name: str, arguments: dict) -> dict:
    """Esegue uno strumento e torna il risultato nel formato MCP.

    Il risultato e' sempre un blocco di testo dentro `content`; `isError` dice
    al client se la chiamata e' andata male senza che debba indovinarlo.
    """
    arguments = arguments or {}

    def _text(text: str, is_error: bool = False) -> dict:
        return {"content": [{"type": "text", "text": text}], "isError": is_error}

    if name == "elenca_agenti":
        return _text(describe_agents(store))
    if name == "elenca_stanze":
        return _text(describe_rooms(store))
    if name == "invia_a_agente":
        agent = _find_agent(store, arguments.get("agente") or "")
        if not agent:
            return _text("agente sconosciuto", is_error=True)
        testo = (arguments.get("testo") or "").strip()
        if not testo:
            return _text("testo mancante", is_error=True)
        reply = hub.say_to_agent_now(agent["id"], testo)
        if reply.get("error"):
            return _text(reply["error"], is_error=True)
        return _text(reply.get("text") or "(nessuna risposta)")
    if name == "scrivi_in_stanza":
        room = _find_room(store, arguments.get("stanza") or "")
        if not room:
            return _text("stanza sconosciuta", is_error=True)
        testo = (arguments.get("testo") or "").strip()
        if not testo:
            return _text("testo mancante", is_error=True)
        reply = hub.room_say(room["id"], testo)
        if reply.get("error"):
            return _text(reply["error"], is_error=True)
        return _text("scritto nella stanza " + room["name"])
    if name == "cerca_conversazioni":
        query = (arguments.get("query") or "").strip()
        if not query:
            return _text("query mancante", is_error=True)
        try:
            limit = max(1, min(int(arguments.get("limite") or 10), 60))
        except (TypeError, ValueError):
            limit = 10
        rows = store.search_messages(query, limit=limit)
        if not rows:
            return _text("nessun risultato")
        lines = []
        for row in rows:
            lines.append(f"[{row['author']} in {row['thread']}] {row['snippet']}")
        return _text("\n".join(lines))
    return _text(f"strumento sconosciuto: {name}", is_error=True)


def dispatch(store, hub, method: str, params: dict | None = None) -> dict:
    """Una richiesta JSON-RPC e il suo risultato, o un McpError.

    `server/discover` e `initialize` sono la stretta di mano: un client moderno
    comincia con il primo, uno della vecchia scuola col secondo. Entrambi
    rispondono senza errori, cosi' il client sa che davanti c'e' un server MCP
    e procede con `tools/list`.
    """
    params = params or {}
    if method == "ping":
        return {}
    if method == "server/discover":
        return {"protocolVersion": VERSION, "serverInfo": SERVER_INFO}
    if method == "initialize":
        return {
            "protocolVersion": VERSION,
            "serverInfo": SERVER_INFO,
            "capabilities": {"tools": {}},
        }
    if method == "tools/list":
        return {"tools": tools_list()}
    if method == "tools/call":
        name = (params.get("name") or "").strip()
        if not _tool_named(name):
            raise McpError(-32602, f"strumento sconosciuto: {name}")
        return call_tool(store, hub, name, params.get("arguments") or {})
    raise McpError(-32601, f"metodo sconosciuto: {method}")


# -- `approve`: le richieste di permesso di una CLI esterna (S16b) ----------------
#
# Claude Code, lanciato dal driver con `--permission-prompt-tool mcp__ryzhuk__approve`, chiede
# qui il permesso per ogni strumento che non ha gia' consentito. La rotta e' separata da
# `/api/mcp/rpc`: la apre solo il gettone della corsa (intestazione `X-Ryzhuk-Run`), che il
# driver scrive nella configurazione MCP della CLI e cancella a fine corsa. L'unico strumento
# e' `approve`, ed e' un confine di sicurezza: nega per difetto.

AGENT_RPC_PATH = "/api/agenti-esterni/rpc"
APPROVE_MAX = 8000  # oltre, la richiesta non si mostra intera: si nega, mai a meta'
ALERT_MAX = 200

APPROVE: dict = {
    "name": "approve",
    "description": (
        "Chiede al capo di Ryzhuk OS il permesso di usare uno strumento. Risponde "
        "con behavior allow o deny."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "tool_name": {"type": "string"},
            "input": {"type": "object"},
            "tool_use_id": {"type": "string"},
        },
        "required": ["tool_name", "input"],
    },
}


def _decision(payload: dict) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]}


def _deny(message: str) -> dict:
    return _decision({"behavior": "deny", "message": message})


def approve(token: str, arguments: object) -> dict:
    """Allow solo con l'ok del pannello per questa corsa; ogni altro caso e' deny."""
    found = external_agent_driver.binding(token)
    if found is None:
        return _deny("corsa sconosciuta o finita: nessuna approvazione")
    gate, agent = found.gate, found.agent
    try:
        if not isinstance(arguments, dict):
            return _deny("richiesta non valida: nessuna approvazione")
        name, tool_input = arguments.get("tool_name"), arguments.get("input")
        if not isinstance(name, str) or not 0 < len(name.strip()) <= 200:
            return _deny("richiesta senza nome dello strumento: nessuna approvazione")
        if not isinstance(tool_input, dict):
            return _deny("richiesta senza argomenti leggibili: nessuna approvazione")
        name = name.strip()
        stopped = external_agent_driver.halted(gate, agent)
        if stopped:
            return _deny(stopped)
        shown = json.dumps(tool_input, ensure_ascii=False, sort_keys=True, default=str)
        raw = f"{name} {shown}"
        # la lunghezza si misura sul testo vero, non su quello coperto
        if len(raw) > APPROVE_MAX:
            return _deny(
                f"richiesta troppo lunga per un'approvazione (oltre {APPROVE_MAX} caratteri): "
                "dividila in passi piu' piccoli"
            )
        # il capo vede tutto cio' che approva, con coperti solo i valori dei segreti noti;
        # la copertura larga (per forma) vale per registro e avvisi fuori dalla macchina
        panel = external_agent_env.mask_known(raw, found.secrets)
        record = external_agent_env.redact(raw, found.secrets)
        alert = record if len(record) <= ALERT_MAX else record[:ALERT_MAX] + "…"
        gate.check(
            agent,
            external_agent_driver.TOOL_KEY,
            panel,
            subkey=name,
            alert_detail=alert,
            record_detail=record,
            tag=found.run_id,
        )
        stopped = external_agent_driver.halted(gate, agent)
        if stopped:
            return _deny(stopped)
    except Denied as denied:
        return _deny(str(denied))
    except Exception:  # noqa: BLE001 - confine di sicurezza: un guasto e' un no
        return _deny("errore durante l'approvazione: nessuna approvazione")
    return _decision({"behavior": "allow", "updatedInput": tool_input})


def agent_rpc(token: str, body: object) -> tuple[dict, int]:
    """Una richiesta JSON-RPC della CLI esterna: (risposta, stato HTTP)."""
    if not isinstance(body, dict):
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "non valida"},
        }, 400
    call_id = body.get("id")
    method = str(body.get("method") or "")
    raw = body.get("params")
    params: dict = raw if isinstance(raw, dict) else {}

    def _answer(result: dict) -> tuple[dict, int]:
        return {"jsonrpc": "2.0", "id": call_id, "result": result}, 200

    def _error(code: int, message: str) -> tuple[dict, int]:
        return {"jsonrpc": "2.0", "id": call_id, "error": {"code": code, "message": message}}, 200

    if external_agent_driver.binding(token) is None:
        return _error(-32001, "corsa sconosciuta o finita")
    if method.startswith("notifications/"):
        return {}, 202
    if method == "ping":
        return _answer({})
    if method == "initialize":
        wanted = params.get("protocolVersion")
        return _answer(
            {
                "protocolVersion": wanted if isinstance(wanted, str) and wanted else VERSION,
                "serverInfo": SERVER_INFO,
                "capabilities": {"tools": {}},
            }
        )
    if method == "tools/list":
        return _answer({"tools": [APPROVE]})
    if method == "tools/call":
        if params.get("name") != "approve":
            return _error(-32602, "strumento sconosciuto: qui c'e' solo approve")
        return _answer(approve(token, params.get("arguments")))
    return _error(-32601, f"metodo sconosciuto: {method[:60]}")
