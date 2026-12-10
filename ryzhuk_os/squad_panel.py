"""Plancia della squadra (S14b): token del pannello, pause per agente, viste in lettura.

Niente HTTP qui: il server chiama queste funzioni dalle sue rotte.

Token del pannello. Il token di `data/token.txt` e' dato anche ai client MCP, quindi non
dice se a scrivere e' il capo dalla plancia o un programma. Il pannello ha un segreto
suo: generato a ogni avvio, solo in memoria (mai su disco, mai nella pagina), mandato al
browser come cookie HttpOnly quando il browser apre la plancia. Il fetch della pagina lo
rimanda da solo; i client MCP, che non imitano un browser, non lo ricevono. Si rinnova a
ogni riavvio (`rotate`).

Limite noto (revisione 10/12/2026): non e' una barriera contro un processo locale ostile
con una shell sull'host. Basta `curl -H "Sec-Fetch-Dest: document"` sulla porta per
ottenere token e cookie. I cookie, inoltre, non distinguono le porte (SameSite non separa
porte dello stesso host). Protegge da client che non imitano un browser.
"""

from __future__ import annotations

import hmac
import secrets
import threading
from http.cookies import CookieError, SimpleCookie
from typing import Any, Callable

from .organization import INTERNAL_PREFIX

PANEL_COOKIE_PREFIX = "rz_panel_"
PAUSED_AGENTS_SETTING = "squad.paused_agents"
PANEL_ONLY = "Si fa solo dal pannello della plancia: ricarica la pagina e riprova."


def cookie_name(port: int) -> str:
    """Un nome per porta, cosi' due server non si pestano (non e' una separazione di sicurezza:
    i cookie dello stesso host valgono su tutte le porte)."""
    return PANEL_COOKIE_PREFIX + str(int(port or 0))


def browser_navigation(headers: Any) -> bool:
    """La richiesta dichiara di essere il browser che apre la pagina?

    L'intestazione e' falsificabile da qualunque programma locale: vale solo contro i client
    che non imitano un browser (vedi il limite noto in cima al modulo).
    """
    if not headers:
        return False
    return str(headers.get("Sec-Fetch-Dest") or "").strip().lower() == "document"


class PanelToken:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._value = secrets.token_urlsafe(32)

    def rotate(self) -> None:
        with self._lock:
            self._value = secrets.token_urlsafe(32)

    def cookie(self, port: int) -> str:
        with self._lock:
            value = self._value
        return f"{cookie_name(port)}={value}; Path=/; HttpOnly; SameSite=Strict"

    def matches(self, cookie_header: str | None, port: int) -> bool:
        if not cookie_header:
            return False
        jar: SimpleCookie = SimpleCookie()
        try:
            jar.load(cookie_header)
        except CookieError:
            return False
        morsel = jar.get(cookie_name(port))
        sent = morsel.value if morsel is not None else ""
        if not sent:
            return False
        with self._lock:
            value = self._value
        return hmac.compare_digest(sent.encode("utf-8"), value.encode("utf-8"))


class AgentPauses:
    """Pausa per agente: stato nel `LeadAgent`, elenco salvato nelle impostazioni.

    Salvarlo serve perche' un riavvio non rimetta al lavoro un agente fermato dal capo.
    """

    def __init__(self, store: Any, lead: Any) -> None:
        self.store = store
        self.lead = lead
        self._lock = threading.Lock()
        saved = store.setting(PAUSED_AGENTS_SETTING)
        ids = [str(x) for x in saved if str(x)] if isinstance(saved, list) else []
        self._paused: set[str] = set()
        for agent_id in ids:
            try:
                lead.pause_agent(agent_id, "pausa ripristinata all'avvio")
            except ValueError:
                continue  # agente disattivato: non torna in pausa
            self._paused.add(agent_id)

    def is_paused(self, agent_id: Any) -> bool:
        if not agent_id:
            return False
        with self._lock:
            return str(agent_id) in self._paused

    def paused_ids(self) -> list[str]:
        with self._lock:
            return sorted(self._paused)

    def set(self, agent_id: str, paused: bool, reason: str = "") -> bool:
        """Mette in pausa o riprende; False se era gia' cosi'. ValueError se non si puo'."""
        agent_id = str(agent_id or "").strip()
        if not agent_id:
            raise ValueError("manca l'agente")
        why = reason.strip() or ("fermato dal capo" if paused else "ripreso dal capo")
        with self._lock:
            if paused == (agent_id in self._paused):
                return False
            if paused:
                self.lead.pause_agent(agent_id, why)
                self._paused.add(agent_id)
            else:
                self.lead.resume_agent(agent_id, why)
                self._paused.discard(agent_id)
            self.store.set_setting(PAUSED_AGENTS_SETTING, sorted(self._paused))
        return True


# -- viste in lettura --------------------------------------------------------------


def _messages(store: Any, thread: str, redact: Callable[[str], str] | None) -> list[dict]:
    rows = store.messages(thread)
    if redact is not None:
        for row in rows:
            row["text"] = redact(row.get("text") or "")
    return rows


def _agent_ref(agent: dict | None) -> dict | None:
    if not agent:
        return None
    return {"id": agent["id"], "name": agent.get("name") or ""}


def chat_view(
    store: Any,
    organization: Any,
    room: dict,
    *,
    paused: bool,
    pauses: AgentPauses,
    redact: Callable[[str], str] | None = None,
) -> dict:
    """La chat con il capo-squadra: messaggi, piano in attesa, chi e' fermo."""
    agents = []
    for agent_id in room.get("members") or []:
        agent = store.agent(agent_id)
        if agent:
            agents.append(
                {
                    "id": agent["id"],
                    "name": agent.get("name") or "",
                    "paused": pauses.is_paused(agent["id"]),
                }
            )
    return {
        "squadId": room["id"],
        "lead": _agent_ref(organization.room_lead(room)),
        "messages": _messages(store, "room:" + room["id"], redact),
        "pendingPlan": organization.pending_plan(room["id"]),
        "paused": bool(paused),
        "agents": agents,
    }


def conversations_view(
    store: Any,
    room: dict,
    agent_filter: str = "",
    *,
    redact: Callable[[str], str] | None = None,
) -> dict:
    """I fili interni della squadra (piano, lavori, sintesi), in sola lettura.

    `agentModel` e' il modello configurato ora per l'agente: l'archivio dei messaggi non
    salva il modello di ogni turno; costi e token invece sono quelli del turno.
    """
    room_id = room["id"]
    lead_threads = [
        (INTERNAL_PREFIX + "lead-plan:" + room_id, "plan"),
        (INTERNAL_PREFIX + "lead-synthesis:" + room_id, "synthesis"),
    ]
    work = [
        (INTERNAL_PREFIX + "work:" + room_id + ":" + aid, "work", aid)
        for aid in room.get("members") or []
    ]
    wanted = str(agent_filter or "").strip()
    conversations = []
    candidates = [(thread, kind, "") for thread, kind in lead_threads] + work
    for thread, kind, owner in candidates:
        rows = _messages(store, thread, redact)
        if not rows:
            continue
        if wanted and owner != wanted and not any(r.get("agentId") == wanted for r in rows):
            continue
        agent_id = owner or next((r["agentId"] for r in rows if r.get("agentId")), "")
        agent = store.agent(agent_id) if agent_id else None
        conversations.append(
            {
                "thread": thread,
                "kind": kind,
                "agentId": agent_id,
                "agentModel": (agent or {}).get("model") or "",
                "messages": rows,
            }
        )
    return {"squadId": room_id, "conversations": conversations}


def handoffs_view(organization: Any, room: dict) -> dict:
    """Le copie dei passaggi di consegne al capo-squadra (senza capo o bus: nessuna)."""
    lead = organization.room_lead(room)
    if not lead or organization.bus is None:
        return {"squadId": room["id"], "handoffs": []}
    inbox = organization.inbox_for(room["id"], lead["id"])
    return {"squadId": room["id"], "handoffs": [m.to_dict() for m in inbox.copies()]}
