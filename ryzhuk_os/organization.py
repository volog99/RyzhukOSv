"""Hierarchical Director -> department Lead -> specialist coordination."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import uuid

from .agent_inbox import AgentInbox
from .agent_message_bus import AgentMessage
from .context_builder import BoardView, board_block
from .contracts.common import ContractValidationError
from .owner_inbox import InboxItem

_log = logging.getLogger(__name__)

DIRECTOR_SETTING = "organization.director_agent_id"
ROOM_LEAD_PREFIX = "organization.room_lead."
INTERNAL_PREFIX = "organization.internal."

DIRECTOR_SYSTEM = """Sei il Direttore di Ryzhuk OS. L'utente parla con te. Coordina solo i reparti configurati nel contesto. Rispondi con JSON valido senza markdown: {"answer":"risposta breve","delegations":[{"roomId":"ID","brief":"incarico"}]}. Se non serve un reparto, usa delegations []."""
LEAD_SYSTEM = """Sei il capo-squadra di Ryzhuk OS. Parli con il capo e coordini gli agenti della tua squadra. Prima che un agente lavori proponi un piano breve: chi fa cosa. Il piano parte solo quando il capo scrive «Approva piano»; fino ad allora nessuno lavora. Rispondi con JSON valido senza markdown: {"summary":"il piano in breve per il capo","plan":[{"agentId":"ID","task":"incarico"}]}. Se puoi rispondere da solo, senza agenti, usa plan [] e metti la risposta in summary."""
APPROVE_PHRASE = "approva piano"
CODE_LENGTH = 8  # il codice breve del piano: le prime cifre della sua impronta
PLAN_REF_PREFIX = "squad-plan:"
SYNTHESIS_SYSTEM = """Produci la risposta finale per l'utente: chiara, concreta, senza parlare di JSON o del coordinamento interno."""


def _obj(text):
    text = (text or "").strip()
    a, b = text.find("{"), text.rfind("}")
    if a >= 0 and b > a:
        try:
            value = json.loads(text[a : b + 1])
            if isinstance(value, dict):
                return value
        except (TypeError, ValueError):
            pass
    return {}


def _approval(text):
    """(è un «Approva piano»?, codice breve del piano scritto dopo la frase o "")."""
    words = text.strip().strip(".!").strip().casefold().split()
    if " ".join(words[:2]) != APPROVE_PHRASE or len(words) > 3:
        return False, ""
    code = words[2].strip(".!") if len(words) == 3 else ""
    if code and not all(c in "0123456789abcdef" for c in code):
        return False, ""
    return True, code


class OrganizationCoordinator:
    def __init__(self, store, hub, publish, board=None):
        # `board(room_id)` da' i post di bacheca della squadra; entrano negli incarichi
        # solo attraverso il filtro unico `context_builder.board_block` (S12).
        self.store, self.hub, self.publish = store, hub, publish
        self.board = board
        # Istanze del server collegate con `connect` (S14a): nessun bus o inbox propri.
        self.bus = None
        self.owner_inbox = None
        self._unsubscribe = None
        # Piani in attesa di «Approva piano», per squadra; in memoria come la Inbox del capo.
        self._pending: dict[str, dict] = {}
        self._pending_lock = threading.Lock()

    def connect(self, *, bus=None, owner_inbox=None):
        """Collega il bus dei messaggi tra agenti e la Inbox del capo gia' esistenti."""
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        self.bus, self.owner_inbox = bus, owner_inbox
        if bus is not None:
            self._unsubscribe = bus.subscribe(self._on_bus_message)

    def inbox_for(self, room_id, agent_id):
        """La inbox dell'agente sul bus condiviso; il capo-squadra riceve in copia i
        passaggi di consegne dei membri della sua squadra."""
        if self.bus is None:
            raise ValueError("il bus dei messaggi tra agenti non e' collegato")
        room = self.store.room(room_id) if room_id else None
        copies: tuple = ()
        project = ""
        if room:
            lead = self.room_lead(room)
            if lead and lead["id"] == agent_id:
                copies = tuple(room.get("members") or ())
                project = "squad:" + room["id"]
        return AgentInbox(self.bus, agent_id, copies_from=copies, copies_project=project)

    def _on_bus_message(self, message):
        """Ogni incarico o passaggio di consegne di una squadra diventa un evento
        `squad.agentMessage` per la plancia del capo-squadra."""
        channel = {"task_assignment": "assignment", "handoff": "handoff"}.get(message.type)
        if not channel:
            return
        for room in self._rooms_of(message):
            lead = self.room_lead(room)
            if not lead:
                continue
            sender = lead["id"] if message.sender == "lead" else message.sender
            self.publish(
                {
                    "event_id": "agent-message:" + message.message_id + ":" + room["id"],
                    "kind": "squad.agentMessage",
                    "squad_id": room["id"],
                    "agent_id": sender,
                    "channel": channel,
                    "thread": channel + ":" + (message.task_id or message.project_id),
                    "message_id": message.message_id,
                    "to_agent_id": message.recipient,
                    "preview": message.summary[:280],
                }
            )

    def _rooms_of(self, message):
        """La squadra del messaggio: quella del progetto `squad:<id>`, altrimenti quelle in
        cui mittente e destinatario sono entrambi membri. Un messaggio del capo generico
        ("lead") senza squadra nel progetto non si attribuisce: sarebbe un'ipotesi."""
        for ref in (message.project_id, message.task_id):
            ref = str(ref or "")
            if ref.startswith("squad:"):
                room = self.store.room(ref[len("squad:") :])
                return [room] if room else []
        if message.sender == "lead":
            return []
        return [
            room
            for room in self.store.rooms()
            if {message.sender, message.recipient} <= set(room.get("members") or ())
        ]

    def _board_for(self, room, agent_id, lead_id):
        """Solo la bacheca comune che l'agente puo' vedere.

        Il risultato dell'incarico entra nella sintesi del capo-squadra, salvata nel filo
        persistente `room:<id>`: lo leggono i membri di oggi e chi entrera' dopo. Per
        questo l'uscita e' condivisa (`shared_output`) e ogni post privato, incarico o
        passaggio di consegne resta fuori dal prompt dell'incarico.
        """
        if self.board is None:
            return ""
        room_id = room["id"]
        readers = tuple(str(m) for m in room.get("members") or ()) + (lead_id,)
        try:
            posts = list(self.board(room_id) or ())
        except Exception:  # una bacheca illeggibile non ferma l'incarico
            return ""
        items = board_block(
            BoardView(
                posts=posts,
                agent_id=agent_id,
                lead_id=lead_id,
                squad_id=room_id,
                output_readers=readers,
                shared_output=True,
            )
        )
        if not items:
            return ""
        return "\nBACHECA: " + json.dumps(items, ensure_ascii=False)

    def director(self):
        wanted = str(self.store.setting(DIRECTOR_SETTING) or "").strip()
        agent = self.store.agent(wanted) if wanted else None
        return agent if agent and agent.get("enabled") else None

    def room_lead(self, room):
        wanted = str(self.store.setting(ROOM_LEAD_PREFIX + room["id"]) or "").strip()
        agent = self.store.agent(wanted) if wanted else None
        if not agent or not agent.get("enabled") or wanted not in room.get("members", []):
            return None
        return agent

    def configure_director(self, agent_id):
        if not self.store.agent(agent_id):
            raise ValueError("agente direttore sconosciuto")
        self.store.set_setting(DIRECTOR_SETTING, agent_id)
        return self.store.agent(agent_id)

    def configure_room_lead(self, room_id, agent_id):
        room = self.store.room(room_id)
        if not room:
            raise ValueError("stanza sconosciuta")
        if not self.store.agent(agent_id):
            raise ValueError("agente capo sconosciuto")
        if agent_id not in room.get("members", []):
            raise ValueError("il capo reparto deve appartenere alla squadra")
        self.store.set_setting(ROOM_LEAD_PREFIX + room_id, agent_id)
        return self.store.agent(agent_id)

    def organization(self):
        rooms = []
        for room in self.store.rooms():
            lead = self.room_lead(room)
            members = []
            for aid in room.get("members", []):
                a = self.store.agent(aid)
                if a:
                    members.append(
                        {
                            "id": a["id"],
                            "name": a["name"],
                            "role": a.get("role") or "",
                            "capabilities": a.get("capabilities") or [],
                        }
                    )
            rooms.append(
                {
                    "id": room["id"],
                    "name": room["name"],
                    "topic": room.get("topic") or "",
                    "leadId": lead["id"] if lead else "",
                    "leadName": lead["name"] if lead else "",
                    "members": members,
                }
            )
        d = self.director()
        return {
            "directorId": d["id"] if d else "",
            "directorName": d["name"] if d else "",
            "rooms": rooms,
        }

    def _ask(self, agent, system, prompt, thread, board=""):
        # Il blocco di bacheca va solo al modello: il filo salvato (e la ricerca nelle
        # conversazioni) ha soltanto l'incarico.
        allowed, why = self.hub.gate.may_start(agent)
        if not allowed:
            return "[bloccato: " + str(why) + "]"
        self.store.add_message(thread, "user", "Organizzazione", prompt)
        self.hub.ask(
            agent,
            system,
            [{"role": "user", "content": [{"text": prompt + board}]}],
            thread,
            wait=True,
        )
        return self.hub._reply_of(thread) or ""

    def room_chat(
        self, room_id, text, attachments=None, *, from_owner=False, plan_hash="", actor_name=""
    ):
        """`from_owner`: True solo dalla rotta HTTP del capo (`/api/rooms/{id}/say`), mai
        con una chiave API. Un testo scritto da un modello (la delega del Direttore) non
        approva mai un piano. `plan_hash`: l'impronta del piano che il capo ha davanti
        (in alternativa il codice breve scritto dopo «Approva piano»). `actor_name`: chi
        approva, per il registro."""
        room = self.store.room(room_id) if room_id else None
        if not room:
            return {"error": "stanza sconosciuta"}
        lead = self.room_lead(room)
        if not lead:
            return {"error": "questa stanza non ha un capo reparto configurato"}
        text = str(text or "")
        approve, code = _approval(text)
        if approve and not from_owner:
            return {
                "error": "solo il capo approva il piano della squadra, dalla chat della squadra"
            }
        thread = "room:" + room_id
        msg = self.store.add_message(thread, "user", "Operatore", text)
        if attachments:
            msg["attachments"] = attachments(msg["id"])
        self.publish({"kind": "message", "message": msg})
        if approve:
            seen = {"hash": str(plan_hash or "").strip(), "code": code, "by": actor_name}
            return self._approve_plan(room, lead, thread, seen)
        return self._propose_plan(room, lead, thread, text)

    def _reply(self, thread, lead, text, **extra):
        reply = self.store.add_message(thread, "agent", lead["name"], text, agent_id=lead["id"])
        self.publish({"kind": "message", "message": reply})
        return {"ok": True, "agentId": lead["id"], "agentName": lead["name"], **extra}

    def _specialists(self, room, lead):
        found = []
        for aid in room.get("members", []):
            a = self.store.agent(aid)
            if a and a["id"] != lead["id"] and a.get("enabled"):
                found.append(a)
        return found

    def _propose_plan(self, room, lead, thread, text):
        """Il capo-squadra propone il piano; nessuno lavora finche' non arriva l'ok."""
        room_id = room["id"]
        specialists = self._specialists(room, lead)
        roster = [
            {
                "id": a["id"],
                "name": a["name"],
                "role": a.get("role") or "",
                "capabilities": a.get("capabilities") or [],
            }
            for a in specialists
        ]
        raw = self._ask(
            lead,
            LEAD_SYSTEM,
            "SQUADRA: "
            + room["name"]
            + "\nRICHIESTA: "
            + text
            + "\nAGENTI: "
            + json.dumps(roster, ensure_ascii=False),
            INTERNAL_PREFIX + "lead-plan:" + room_id,
        )
        answer = _obj(raw)
        allowed = {a["id"]: a for a in specialists}
        steps = []
        for item in answer.get("plan") or []:
            if not isinstance(item, dict):
                continue
            aid, task = str(item.get("agentId") or ""), str(item.get("task") or "").strip()
            if aid in allowed and task:
                steps.append({"agentId": aid, "task": task})
        summary = str(answer.get("summary") or "").strip()
        pending = None
        lines = ["Piano proposto" + (": " + summary if summary else ":")]
        lines += ["- " + allowed[s["agentId"]]["name"] + ": " + s["task"] for s in steps]
        if steps:
            pending = {"item_id": "", "text": text, "plan": steps}
            pending["item_id"] = self._enqueue_plan(room_id, pending, lines)
        # un solo passaggio sotto il lucchetto: il vecchio piano esce e il nuovo entra insieme
        with self._pending_lock:
            old = self._pending.pop(room_id, None)
            if pending is not None:
                self._pending[room_id] = pending
            self._deny(old, "sostituito da una richiesta nuova")
        if pending is None:
            direct = summary or ("" if answer else str(raw or "").strip())
            return self._reply(thread, lead, direct or "Non sono riuscito a completare il lavoro.")
        lines.append("")
        plan_hash = self._plan_hash(room_id, pending)
        lines.append(
            "Scrivi «Approva piano "
            + plan_hash[:CODE_LENGTH]
            + "» per avviarlo, oppure scrivi cosa cambiare."
        )
        return self._reply(thread, lead, "\n".join(lines), pending=True, planHash=plan_hash)

    def pending_plan(self, room_id):
        """Il piano in attesa del capo nella squadra (impronta, codice breve, passi), o None."""
        with self._pending_lock:
            pending = self._pending.get(room_id) if room_id else None
            if not pending:
                return None
            plan_hash = self._plan_hash(room_id, pending)
            return {
                "hash": plan_hash,
                "code": plan_hash[:CODE_LENGTH],
                "itemId": pending["item_id"],
                "plan": [dict(step) for step in pending["plan"]],
            }

    @staticmethod
    def _plan_hash(room_id, pending):
        """L'impronta si ricalcola dal piano: un piano cambiato non corrisponde piu'."""
        content = {"room": room_id, "text": pending["text"], "plan": pending["plan"]}
        return hashlib.sha256(
            json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()

    def _enqueue_plan(self, room_id, pending, lines):
        if self.owner_inbox is None:
            return ""
        item_id = "squad-plan-" + uuid.uuid4().hex
        count = str(len(pending["plan"])) + " passi in tutto"
        try:
            self.owner_inbox.enqueue(
                InboxItem(
                    id=item_id,
                    kind="approval",
                    resource_ref=PLAN_REF_PREFIX + room_id,
                    resource_hash=self._plan_hash(room_id, pending),
                    detail=(count + "\n" + "\n".join(lines))[:500],
                )
            )
        except Exception:  # la Inbox non ferma la chat: l'ok arriva comunque da qui
            _log.warning("piano della squadra non messo nella Inbox del capo")
            return ""
        return item_id

    def _deny(self, old, reason):
        if not old or not old["item_id"] or self.owner_inbox is None:
            return
        item = self.owner_inbox.get(old["item_id"])
        if item is not None and item.state == "pending":
            try:
                self.owner_inbox.act(old["item_id"], "deny")
            except (ContractValidationError, KeyError):
                _log.info("piano precedente non chiuso nella Inbox: %s", reason)

    def _plan_refusal(self, room_id, pending):
        """None se il piano puo' partire, altrimenti il motivo per il capo."""
        if not pending["item_id"] or self.owner_inbox is None:
            return None
        item = self.owner_inbox.get(pending["item_id"])
        if item is None:
            return "Il piano non è più nella Inbox: chiedi un piano nuovo."
        if item.state == "approved":
            return None
        if item.state == "denied":
            return "Il piano è stato rifiutato: non parte. Scrivi una richiesta nuova."
        if item.state == "postponed":
            return "Il piano è rimandato nella Inbox: non parte. Scrivi una richiesta nuova."
        try:
            self.owner_inbox.act(pending["item_id"], "approve", self._plan_hash(room_id, pending))
        except (ContractValidationError, KeyError):
            return "Il piano non è più valido (scaduto o cambiato): chiedi un piano nuovo."
        return None

    def _unbound(self, room_id, pending, seen):
        """None se l'ok riguarda proprio il piano in attesa, altrimenti cosa dire al capo.

        L'ok vale per il piano che il capo ha davanti: impronta mandata dalla plancia,
        codice breve scritto in chat, oppure l'ok gia' dato a quel piano nella Inbox."""
        current = self._plan_hash(room_id, pending)
        changed = (
            "Il piano in attesa è cambiato da quando l'hai visto: rileggi l'ultimo piano "
            "e approva quello."
        )
        if seen["hash"]:
            return None if seen["hash"] == current else changed
        if seen["code"]:
            code_ok = len(seen["code"]) >= CODE_LENGTH and current.startswith(seen["code"])
            return None if code_ok else changed
        if pending["item_id"] and self.owner_inbox is not None:
            item = self.owner_inbox.get(pending["item_id"])
            if item is not None and item.state == "approved":
                return None
        return (
            "Per avviare il piano scrivi «Approva piano "
            + current[:CODE_LENGTH]
            + "»: così l'ok vale per il piano che hai davanti."
        )

    def _approve_plan(self, room, lead, thread, seen):
        room_id = room["id"]
        with self._pending_lock:
            pending = self._pending.get(room_id)
            unbound = self._unbound(room_id, pending, seen) if pending else None
            if pending and unbound is None:
                self._pending.pop(room_id, None)
        if not pending:
            return self._reply(
                thread, lead, "Non c'è un piano in attesa di approvazione: scrivi prima cosa serve."
            )
        if unbound:  # il piano resta in attesa: nessun ok e' stato dato
            return self._reply(thread, lead, unbound)
        refusal = self._plan_refusal(room_id, pending)
        self._audit(room, lead, pending, "rifiutato" if refusal else "ok", refusal or "", seen)
        if refusal:
            return self._reply(thread, lead, refusal)
        text = pending["text"]
        results = []
        for step in pending["plan"]:
            aid, task = step["agentId"], step["task"]
            a = self.store.agent(aid)
            if not a or aid not in room.get("members", []) or not a.get("enabled"):
                continue
            message_id = self._assign(room_id, lead, aid, task, text)
            answer = self._ask(
                a,
                "Sei uno specialista di Ryzhuk OS. Esegui l'incarico assegnato e restituisci risultato ed eventuali blocchi.",
                "Obiettivo: " + text + "\nIl tuo incarico: " + task,
                INTERNAL_PREFIX + "work:" + room_id + ":" + aid,
                board=self._board_for(room, aid, lead["id"]),
            )
            self._close_assignment(message_id, aid, answer)
            results.append({"agent": a["name"], "result": answer})
        final = self._ask(
            lead,
            SYNTHESIS_SYSTEM,
            "INCARICO: " + text + "\nRISULTATI: " + json.dumps(results, ensure_ascii=False),
            INTERNAL_PREFIX + "lead-synthesis:" + room_id,
        )
        return self._reply(thread, lead, final or "Non sono riuscito a completare il lavoro.")

    def _audit(self, room, lead, pending, outcome, why, seen):
        """L'ok al piano resta nel registro (`ledger.py`): chi approva, chi propone, cosa
        avvia. `actor` resta la categoria del registro («operatore»); il nome di chi
        approva va nel dettaglio."""
        ledger = getattr(self.store, "ledger", None)
        if ledger is None:
            return
        by = str(seen.get("by") or "").strip() or "capo"
        try:
            ledger.write(
                action="squad.plan.approve",
                outcome=outcome,
                actor="operatore",
                agent={},
                detail=room["name"]
                + " (capo-squadra "
                + lead["name"]
                + ", ok di "
                + by
                + "): "
                + ", ".join(s["agentId"] for s in pending["plan"]),
                why=why or "«Approva piano» dal capo nella chat della squadra",
            )
        except Exception:  # il registro illeggibile non annulla la decisione del capo
            _log.warning("ok al piano della squadra non scritto nel registro")

    def _assign(self, room_id, lead, agent_id, task, objective):
        """L'incarico passa dal bus come messaggio `task_assignment` (capo-squadra -> agente)
        e si chiude con l'esito quando torna il risultato."""
        # Idea da camel-ai/camel/camel/societies/workforce/task_channel.py (Apache-2.0):
        # incarico pubblicato su un canale condiviso, chiuso al ritorno del risultato.
        if self.bus is None:
            return ""
        try:
            return self.bus.publish(
                AgentMessage(
                    type="task_assignment",
                    sender=lead["id"],
                    recipient=agent_id,
                    summary=task[:240],
                    project_id="squad:" + room_id,
                    objective=objective,
                    requested_action="esegui l'incarico e restituisci il risultato",
                )
            )
        except Exception:  # un bus non disponibile non ferma l'incarico
            _log.warning("incarico non registrato sul bus dei messaggi tra agenti")
            return ""

    def _close_assignment(self, message_id, agent_id, answer):
        if not message_id or self.bus is None:
            return
        try:
            if str(answer or "").startswith("[bloccato"):
                self.bus.reject(message_id, agent_id, reason="incarico bloccato")
            else:
                self.bus.ack(message_id, agent_id, note="risultato consegnato")
        except Exception:  # l'esito mancato non cancella il risultato gia' ottenuto
            _log.warning("esito dell'incarico non registrato sul bus")

    def director_chat(self, text, attachments=None):
        director = self.director()
        if not director:
            return {"error": "configura prima un agente come Direttore di Ryzhuk OS"}
        thread = "director:" + director["id"]
        msg = self.store.add_message(thread, "user", "Operatore", text)
        if attachments:
            msg["attachments"] = attachments(msg["id"])
        self.publish({"kind": "message", "message": msg})
        org = self.organization()
        raw = self._ask(
            director,
            DIRECTOR_SYSTEM,
            "ORGANIZZAZIONE: " + json.dumps(org, ensure_ascii=False) + "\nRICHIESTA: " + text,
            INTERNAL_PREFIX + "director-plan",
        )
        plan = _obj(raw) or {"answer": raw, "delegations": []}
        reports = []
        for item in plan.get("delegations") or []:
            rid, brief = str(item.get("roomId") or ""), str(item.get("brief") or "")
            if not rid or not brief:
                continue
            result = self.room_chat(rid, brief)
            room = self.store.room(rid)
            reports.append(
                {
                    "room": room["name"] if room else rid,
                    "status": "ok" if not result.get("error") else "error",
                    "detail": result.get("error")
                    or ("piano in attesa di «Approva piano»" if result.get("pending") else "")
                    or "completato",
                }
            )
        final = str(plan.get("answer") or raw).strip()
        if reports:
            final = (
                self._ask(
                    director,
                    SYNTHESIS_SYSTEM,
                    "RICHIESTA: "
                    + text
                    + "\nRISULTATI REPARTI: "
                    + json.dumps(reports, ensure_ascii=False),
                    INTERNAL_PREFIX + "director-synthesis",
                )
                or final
            )
        reply = self.store.add_message(
            thread,
            "agent",
            director["name"],
            final or "Non ho una risposta da restituire.",
            agent_id=director["id"],
        )
        self.publish({"kind": "message", "message": reply})
        return {"ok": True, "agentId": director["id"], "agentName": director["name"]}
