"""Hierarchical Director -> department Lead -> specialist coordination."""

from __future__ import annotations

import json

from .context_builder import BoardView, board_block

DIRECTOR_SETTING = "organization.director_agent_id"
ROOM_LEAD_PREFIX = "organization.room_lead."
INTERNAL_PREFIX = "organization.internal."

DIRECTOR_SYSTEM = """Sei il Direttore di Ryzhuk OS. L'utente parla con te. Coordina solo i reparti configurati nel contesto. Rispondi con JSON valido senza markdown: {"answer":"risposta breve","delegations":[{"roomId":"ID","brief":"incarico"}]}. Se non serve un reparto, usa delegations []."""
LEAD_SYSTEM = """Sei il Capo Reparto di Ryzhuk OS. Coordina gli specialisti del tuo reparto. Rispondi con JSON valido senza markdown: {"plan":[{"agentId":"ID","task":"incarico"}]}. Se puoi risolvere direttamente usa plan []."""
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


class OrganizationCoordinator:
    def __init__(self, store, hub, publish, board=None):
        # `board(room_id)` da' i post di bacheca della squadra; entrano negli incarichi
        # solo attraverso il filtro unico `context_builder.board_block` (S12).
        self.store, self.hub, self.publish = store, hub, publish
        self.board = board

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

    def room_chat(self, room_id, text, attachments=None):
        room = self.store.room(room_id)
        if not room:
            return {"error": "stanza sconosciuta"}
        lead = self.room_lead(room)
        if not lead:
            return {"error": "questa stanza non ha un capo reparto configurato"}
        thread = "room:" + room_id
        msg = self.store.add_message(thread, "user", "Operatore", text)
        if attachments:
            msg["attachments"] = attachments(msg["id"])
        self.publish({"kind": "message", "message": msg})
        specialists = []
        for aid in room.get("members", []):
            a = self.store.agent(aid)
            if a and a["id"] != lead["id"] and a.get("enabled"):
                specialists.append(
                    {
                        "id": a["id"],
                        "name": a["name"],
                        "role": a.get("role") or "",
                        "capabilities": a.get("capabilities") or [],
                    }
                )
        plan = _obj(
            self._ask(
                lead,
                LEAD_SYSTEM,
                "REPARTO: "
                + room["name"]
                + "\nINCARICO: "
                + text
                + "\nSPECIALISTI: "
                + json.dumps(specialists, ensure_ascii=False),
                INTERNAL_PREFIX + "lead-plan:" + room_id,
            )
        )
        results = []
        for item in plan.get("plan") or []:
            aid, task = str(item.get("agentId") or ""), str(item.get("task") or "")
            a = self.store.agent(aid)
            if (
                not a
                or aid not in room.get("members", [])
                or aid == lead["id"]
                or not a.get("enabled")
            ):
                continue
            answer = self._ask(
                a,
                "Sei uno specialista di Ryzhuk OS. Esegui l'incarico assegnato e restituisci risultato ed eventuali blocchi.",
                "Obiettivo: " + text + "\nIl tuo incarico: " + task,
                INTERNAL_PREFIX + "work:" + room_id + ":" + aid,
                board=self._board_for(room, aid, lead["id"]),
            )
            results.append({"agent": a["name"], "result": answer})
        final = self._ask(
            lead,
            SYNTHESIS_SYSTEM,
            "INCARICO: " + text + "\nRISULTATI: " + json.dumps(results, ensure_ascii=False),
            INTERNAL_PREFIX + "lead-synthesis:" + room_id,
        )
        reply = self.store.add_message(
            thread,
            "agent",
            lead["name"],
            final or "Non sono riuscito a completare il lavoro.",
            agent_id=lead["id"],
        )
        self.publish({"kind": "message", "message": reply})
        return {"ok": True, "agentId": lead["id"], "agentName": lead["name"]}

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
                    "detail": result.get("error") or "completato",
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
