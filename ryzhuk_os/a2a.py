"""A2A: far parlare Ryzhuk OS con agenti esterni, e viceversa.

Agent2Agent (A2A) e' il protocollo aperto della Linux Foundation per
l'interoperabilita' fra agenti opachi: una AgentCard descrive chi sei, e
JSON-RPC 2.0 porta i messaggi. Ryzhuk OS sa fare entrambe le parti: espone i
suoi agenti con una card, e sa mandare un messaggio a un agente esterno di cui
conosce la card. Complementare a MCP: MCP da' gli strumenti, A2A fa parlare
gli agenti.
"""

from __future__ import annotations

from . import safe_http


def agent_card(agent: dict, base_url: str) -> dict:
    """La AgentCard di un agente locale, come la vede un peer A2A."""
    return {
        "name": agent.get("name") or "",
        "description": (agent.get("role") or "").strip() or "agente Ryzhuk OS",
        "url": base_url.rstrip("/") + "/api/a2a/rpc",
        "capabilities": {"streaming": False},
        "skills": [
            {"id": c, "name": c, "description": ""}
            for c in (agent.get("capabilities") or [])
        ],
    }


def text_of_message(message: dict) -> str:
    """Il testo dentro un messaggio A2A, comunque siano incartati i parts."""
    parts = (message or {}).get("parts")
    if parts is None and isinstance(message, dict):
        parts = message.get("content")
    if isinstance(parts, str):
        return parts
    if isinstance(parts, dict):
        parts = [parts]
    if not isinstance(parts, list):
        return str(parts or "")
    pieces = []
    for part in parts:
        if isinstance(part, dict):
            pieces.append(part.get("text") or "")
        else:
            pieces.append(str(part))
    return "\n".join(p for p in pieces if p).strip()


def message(text: str) -> dict:
    """Un messaggio A2A in uscita."""
    return {"role": "user", "parts": [{"kind": "text", "text": text}]}


def text_from_result(data: dict) -> str:
    """Il testo della risposta dentro un result A2A."""
    result = data.get("result") or {}
    out = result.get("message") or result.get("output") or result
    return text_of_message(out if isinstance(out, dict) else {"parts": out})


def send_message(card: dict, text: str, timeout: float = 120.0) -> str:
    """Manda un messaggio a un agente esterno e torna il testo della risposta."""
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "message/send",
        "params": {"message": message(text)},
    }
    response = safe_http.post(card["url"], json=payload, timeout=timeout)
    response.raise_for_status()
    return text_from_result(response.json())
