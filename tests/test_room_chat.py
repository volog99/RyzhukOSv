"""S14a: la chat della squadra con il capo-squadra.

- `room_chat` propone un piano e non delega finche' il capo non scrive «Approva piano»;
- un solo `LeadAgent`, un solo bus e una sola inbox del capo (le istanze del server);
- ogni passaggio di consegne (Handoff) e' in copia al capo-squadra.

Modello finto, archivio finto e bus su sqlite in memoria: niente rete, niente token.
"""

from __future__ import annotations

import json
import pathlib
import re
import sqlite3
import threading
import unittest

from ryzhuk_os import agent_orchestrator, execution_engine, lead_agent
from ryzhuk_os.agent_inbox import AgentInbox
from ryzhuk_os.agent_message_bus import AgentMessage, AgentMessageBus
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.organization import LEAD_SYSTEM, OrganizationCoordinator
from ryzhuk_os.owner_inbox import OwnerInbox

SQUAD = "squadra-sito"
LEAD = "capo"
PLAN = {
    "summary": "A scrive il testo, B lo controlla",
    "plan": [
        {"agentId": "agente-a", "task": "scrivi il testo"},
        {"agentId": "agente-b", "task": "controlla il testo"},
    ],
}


class _Ledger:
    def __init__(self):
        self.rows = []

    def write(self, action, outcome, actor="operatore", agent=None, detail="", why=""):
        self.rows.append(
            {"action": action, "outcome": outcome, "actor": actor, "detail": detail, "why": why}
        )


class _Store:
    def __init__(self):
        self.ledger = _Ledger()
        self.messages = []
        self.agents = {
            aid: {"id": aid, "name": aid, "enabled": True, "role": "", "capabilities": []}
            for aid in (LEAD, "agente-a", "agente-b", "agente-c", "esterno")
        }
        self.room_row = {
            "id": SQUAD,
            "name": "Sito",
            "members": [LEAD, "agente-a", "agente-b", "agente-c"],
        }

    def setting(self, key):
        return LEAD if key.endswith(SQUAD) else ""

    def agent(self, aid):
        return self.agents.get(aid)

    def room(self, rid):
        return self.room_row if rid == SQUAD else None

    def rooms(self):
        return [self.room_row]

    def add_message(self, thread, role, author, text, agent_id=""):
        self.messages.append({"thread": thread, "role": role, "text": text})
        return {"id": str(len(self.messages)), "thread": thread, "text": text}

    def room_texts(self):
        return [m["text"] for m in self.messages if m["thread"] == "room:" + SQUAD]


class _Gate:
    def may_start(self, agent):
        return True, ""


class _Hub:
    """Provider finto: il capo-squadra risponde con `plan`, gli altri ripetono il prompt."""

    def __init__(self, plan=PLAN):
        self.gate = _Gate()
        self.plan = plan
        self.calls = []  # (agente, thread, prompt)
        self.last = {}

    def ask(self, agent, system, messages, thread, wait=True):
        prompt = messages[0]["content"][0]["text"]
        self.calls.append((agent["id"], thread, prompt))
        if "lead-plan" in thread:
            plan = self.plan
            self.last[thread] = plan if isinstance(plan, str) else json.dumps(plan)
        else:
            self.last[thread] = "fatto: " + prompt

    def _reply_of(self, thread):
        return self.last.get(thread, "")

    def specialists_called(self):
        return [aid for aid, _thread, _prompt in self.calls if aid != LEAD]


def _bus():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    return AgentMessageBus(ContractRepository(db, threading.RLock()))


def _coordinator(plan=PLAN, *, bus=None, inbox=None):
    store, hub, events = _Store(), _Hub(plan), []
    coordinator = OrganizationCoordinator(store, hub, events.append)
    coordinator.connect(bus=bus, owner_inbox=inbox)
    return coordinator, store, hub, events


def _owner_ok(coordinator, text="Approva piano"):
    """L'ok del capo dalla rotta della chat, legato al piano che ha davanti."""
    pending = coordinator.pending_plan(SQUAD)
    return coordinator.room_chat(
        SQUAD,
        text,
        from_owner=True,
        actor_name="anna",
        plan_hash=pending["hash"] if pending else "",
    )


class TestPlanBinding(unittest.TestCase):
    def test_the_ok_is_for_the_plan_the_owner_saw(self):
        inbox = OwnerInbox()
        coordinator, store, hub, _events = _coordinator(inbox=inbox)
        coordinator.room_chat(SQUAD, "sito nuovo")
        seen = coordinator.pending_plan(SQUAD)["hash"]
        coordinator.room_chat(SQUAD, "anzi, solo la pagina contatti")  # es. dal Direttore
        coordinator.room_chat(SQUAD, "Approva piano", from_owner=True, plan_hash=seen)
        self.assertEqual(hub.specialists_called(), [])
        self.assertIn("è cambiato", store.room_texts()[-1])
        # il piano nuovo resta in attesa e parte con il suo ok
        self.assertIsNotNone(coordinator.pending_plan(SQUAD))
        _owner_ok(coordinator)
        self.assertEqual(hub.specialists_called(), ["agente-a", "agente-b"])

    def test_an_ok_without_the_plan_fingerprint_does_not_start(self):
        coordinator, store, hub, _events = _coordinator(inbox=OwnerInbox())
        coordinator.room_chat(SQUAD, "sito nuovo")
        coordinator.room_chat(SQUAD, "Approva piano", from_owner=True)
        self.assertEqual(hub.specialists_called(), [])
        self.assertIsNotNone(coordinator.pending_plan(SQUAD))
        self.assertEqual(store.ledger.rows, [])

    def test_the_short_code_in_the_chat_binds_the_ok(self):
        coordinator, store, hub, _events = _coordinator(inbox=OwnerInbox())
        coordinator.room_chat(SQUAD, "sito nuovo")
        code = coordinator.pending_plan(SQUAD)["code"]
        self.assertIn("Approva piano " + code, store.room_texts()[-1])
        coordinator.room_chat(SQUAD, "approva piano " + code.upper() + ".", from_owner=True)
        self.assertEqual(hub.specialists_called(), ["agente-a", "agente-b"])

    def test_a_wrong_code_does_not_start(self):
        coordinator, _store, hub, _events = _coordinator()
        coordinator.room_chat(SQUAD, "sito nuovo")
        coordinator.room_chat(SQUAD, "Approva piano 00000000", from_owner=True)
        self.assertEqual(hub.specialists_called(), [])

    def test_an_ok_already_given_in_the_inbox_is_enough(self):
        inbox = OwnerInbox()
        coordinator, _store, hub, _events = _coordinator(inbox=inbox)
        coordinator.room_chat(SQUAD, "sito nuovo")
        (item,) = inbox.pending()
        inbox.act(item.id, "approve", coordinator.pending_plan(SQUAD)["hash"])
        coordinator.room_chat(SQUAD, "Approva piano", from_owner=True)
        self.assertEqual(hub.specialists_called(), ["agente-a", "agente-b"])

    def test_the_ledger_names_who_approved(self):
        coordinator, store, _hub, _events = _coordinator()
        coordinator.room_chat(SQUAD, "sito nuovo")
        _owner_ok(coordinator)
        (row,) = store.ledger.rows
        self.assertEqual(row["actor"], "operatore")
        self.assertIn("anna", row["detail"])

    def test_pending_plan_is_empty_without_a_plan(self):
        coordinator, _store, _hub, _events = _coordinator()
        self.assertIsNone(coordinator.pending_plan(SQUAD))
        self.assertIsNone(coordinator.pending_plan(""))


class TestRoomSayRoute(unittest.TestCase):
    """Solo chi scrive dal pannello (token o sessione piu' il cookie del pannello, S14b)
    approva in chat; il token da solo e' anche dei client MCP, una chiave API e' una
    credenziale delegata: il loro testo non approva mai."""

    def _say(self, user, body, panel=True):
        from unittest import mock

        from ryzhuk_os import server

        room = {"id": "abc123", "name": "Sito", "owner": "u1", "members": []}
        calls = []

        def room_chat(room_id, text, attachments=None, **kwargs):
            calls.append(kwargs)
            return {"ok": True}

        previous = getattr(server._ctx, "user", None)
        server._ctx.user = user
        server._ctx.panel = panel
        try:
            with (
                mock.patch.object(server.STORE, "room", return_value=room),
                mock.patch.object(
                    server.ORGANIZATION, "room_lead", return_value={"id": LEAD, "name": LEAD}
                ),
                mock.patch.object(server.ORGANIZATION, "room_chat", side_effect=room_chat),
            ):
                match = re.match(r"/api/rooms/([a-f0-9]+)/say", "/api/rooms/abc123/say")
                server._room_say(match, body, {})
        finally:
            server._ctx.user = previous
            server._ctx.panel = False
        (kwargs,) = calls
        return kwargs

    def test_the_owner_session_approves_with_the_plan_shown(self):
        kwargs = self._say(
            {"id": "u1", "username": "anna", "role": "operator"},
            {"text": "Approva piano", "planHash": "abc"},
        )
        self.assertEqual(
            (kwargs["from_owner"], kwargs["actor_name"], kwargs["plan_hash"]),
            (True, "anna", "abc"),
        )

    def test_the_panel_token_is_the_owner(self):
        kwargs = self._say({"id": "admin", "username": "admin", "role": "admin"}, {"text": "x"})
        self.assertTrue(kwargs["from_owner"])

    def test_the_token_without_the_panel_cookie_never_approves(self):
        admin = {"id": "admin", "username": "admin", "role": "admin"}
        kwargs = self._say(admin, {"text": "Approva piano", "planHash": "abc"}, panel=False)
        self.assertFalse(kwargs["from_owner"])

    def test_an_api_key_never_approves(self):
        user = {
            "id": "u1",
            "username": "anna",
            "role": "operator",
            "scopes": ["all"],
            "apiKeyId": "k1",
        }
        kwargs = self._say(user, {"text": "Approva piano", "planHash": "abc"})
        self.assertFalse(kwargs["from_owner"])


class TestPlanApproval(unittest.TestCase):
    def test_the_lead_prompt_asks_for_a_plan_to_approve(self):
        self.assertIn("Approva piano", LEAD_SYSTEM)
        self.assertIn("summary", LEAD_SYSTEM)

    def test_room_chat_does_not_delegate_without_the_ok(self):
        bus, inbox = _bus(), OwnerInbox()
        coordinator, store, hub, _events = _coordinator(bus=bus, inbox=inbox)
        result = coordinator.room_chat(SQUAD, "sito nuovo")
        self.assertTrue(result["ok"])
        self.assertTrue(result["pending"])
        self.assertEqual(hub.specialists_called(), [])
        self.assertFalse([m for m in store.messages if ".work:" in m["thread"]])
        self.assertEqual(bus.pending("agente-a"), [])
        texts = store.room_texts()
        self.assertEqual(len(texts), 2)  # richiesta e piano proposto
        self.assertIn("Approva piano", texts[-1])
        self.assertIn("scrivi il testo", texts[-1])
        (item,) = inbox.pending()
        self.assertEqual((item.kind, item.resource_ref), ("approval", "squad-plan:" + SQUAD))

    def test_after_approva_piano_it_delegates_once(self):
        bus, inbox = _bus(), OwnerInbox()
        coordinator, store, hub, events = _coordinator(bus=bus, inbox=inbox)
        coordinator.room_chat(SQUAD, "sito nuovo")
        (item,) = inbox.pending()
        result = _owner_ok(coordinator, "  approva piano ")
        self.assertTrue(result["ok"])
        self.assertEqual(hub.specialists_called(), ["agente-a", "agente-b"])
        self.assertEqual(inbox.get(item.id).state, "approved")
        prompts = [p for aid, _t, p in hub.calls if aid == "agente-a"]
        self.assertEqual(prompts, ["Obiettivo: sito nuovo\nIl tuo incarico: scrivi il testo"])
        # gli incarichi passano dal bus (canale «assignment») e sono chiusi a lavoro finito
        self.assertEqual(bus.pending("agente-a"), [])
        channels = [e.get("channel") for e in events if e.get("kind") == "squad.agentMessage"]
        self.assertEqual(channels, ["assignment", "assignment"])
        # un secondo «Approva piano» non rilancia il lavoro
        _owner_ok(coordinator)
        self.assertEqual(hub.specialists_called(), ["agente-a", "agente-b"])
        # l'ok del capo resta nel registro, una volta sola
        self.assertEqual(
            [(r["action"], r["outcome"], r["actor"]) for r in store.ledger.rows],
            [("squad.plan.approve", "ok", "operatore")],
        )

    def test_approva_piano_without_a_plan_does_not_call_the_model(self):
        coordinator, store, hub, _events = _coordinator()
        result = _owner_ok(coordinator)
        self.assertTrue(result["ok"])
        self.assertEqual(hub.calls, [])
        self.assertIn("Non c'è un piano", store.room_texts()[-1])

    def test_a_denied_plan_never_starts(self):
        inbox = OwnerInbox()
        coordinator, store, hub, _events = _coordinator(inbox=inbox)
        coordinator.room_chat(SQUAD, "sito nuovo")
        (item,) = inbox.pending()
        inbox.act(item.id, "deny")
        _owner_ok(coordinator)
        self.assertEqual(hub.specialists_called(), [])
        self.assertIn("rifiutato", store.room_texts()[-1])
        self.assertEqual([r["outcome"] for r in store.ledger.rows], ["rifiutato"])

    def test_a_new_request_replaces_the_pending_plan(self):
        inbox = OwnerInbox()
        coordinator, _store, hub, _events = _coordinator(inbox=inbox)
        coordinator.room_chat(SQUAD, "sito nuovo")
        (first,) = inbox.pending()
        coordinator.room_chat(SQUAD, "anzi, solo la pagina contatti")
        self.assertEqual(inbox.get(first.id).state, "denied")
        _owner_ok(coordinator)
        prompts = [p for aid, _t, p in hub.calls if aid == "agente-a"]
        self.assertEqual(
            prompts,
            ["Obiettivo: anzi, solo la pagina contatti\nIl tuo incarico: scrivi il testo"],
        )

    def test_without_a_plan_the_lead_answers_directly(self):
        for reply in ({"summary": "ciao, ecco la risposta", "plan": []}, "risposta libera", ""):
            with self.subTest(risposta=reply):
                coordinator, store, hub, _events = _coordinator(plan=reply)
                result = coordinator.room_chat(SQUAD, "una domanda")
                self.assertTrue(result["ok"])
                self.assertFalse(result.get("pending"))
                self.assertEqual(hub.specialists_called(), [])
                self.assertTrue(store.room_texts()[-1].strip())

    def test_invalid_plan_items_are_dropped_before_the_approval(self):
        plan = {
            "summary": "",
            "plan": [
                {"agentId": "esterno", "task": "fuori squadra"},
                {"agentId": LEAD, "task": "il capo a se stesso"},
                {"agentId": "agente-a", "task": "   "},
                {"agentId": "", "task": "senza agente"},
                {},
                "non un oggetto",
                {"agentId": "agente-b", "task": "controlla"},
            ],
        }
        coordinator, store, hub, _events = _coordinator(plan=plan)
        coordinator.room_chat(SQUAD, "sito")
        self.assertNotIn("fuori squadra", store.room_texts()[-1])
        _owner_ok(coordinator)
        self.assertEqual(hub.specialists_called(), ["agente-b"])

    def test_empty_values_do_not_break(self):
        coordinator, _store, _hub, _events = _coordinator()
        self.assertIn("error", coordinator.room_chat("", ""))
        self.assertIn("error", coordinator.room_chat("altra", "ciao"))
        self.assertTrue(coordinator.room_chat(SQUAD, "")["ok"])

    def test_without_bus_and_inbox_the_chat_still_works(self):
        coordinator, _store, hub, _events = _coordinator()
        coordinator.room_chat(SQUAD, "sito nuovo")
        _owner_ok(coordinator)
        self.assertEqual(hub.specialists_called(), ["agente-a", "agente-b"])

    def test_the_director_delegation_waits_for_the_plan_approval(self):
        coordinator, store, hub, _events = _coordinator()
        original = hub.ask

        def ask(agent, system, messages, thread, wait=True):
            if thread.endswith("director-plan"):
                hub.calls.append((agent["id"], thread, ""))
                hub.last[thread] = json.dumps(
                    {"answer": "ok", "delegations": [{"roomId": SQUAD, "brief": "sito"}]}
                )
                return
            original(agent, system, messages, thread, wait)

        hub.ask = ask
        coordinator.director = lambda: store.agents["esterno"]
        self.assertTrue(coordinator.director_chat("serve un sito")["ok"])
        # lavorano solo il direttore e il capo-squadra (piano): nessuno specialista
        self.assertEqual(set(hub.specialists_called()), {"esterno"})
        self.assertIn("Approva piano", store.room_texts()[-1])

    def test_only_the_owner_route_approves_a_plan(self):
        inbox = OwnerInbox()
        coordinator, store, hub, _events = _coordinator(inbox=inbox)
        coordinator.room_chat(SQUAD, "sito nuovo")
        (item,) = inbox.pending()
        result = coordinator.room_chat(SQUAD, "Approva piano")
        self.assertIn("error", result)
        self.assertEqual(hub.specialists_called(), [])
        self.assertEqual(store.ledger.rows, [])
        self.assertEqual(inbox.get(item.id).state, "pending")
        # il piano resta in attesa: l'ok vero del capo lo avvia
        _owner_ok(coordinator)
        self.assertEqual(hub.specialists_called(), ["agente-a", "agente-b"])

    def test_a_director_brief_equal_to_approva_piano_never_approves(self):
        inbox = OwnerInbox()
        coordinator, store, hub, _events = _coordinator(inbox=inbox)
        original = hub.ask

        def ask(agent, system, messages, thread, wait=True):
            if thread.endswith("director-plan"):
                hub.calls.append((agent["id"], thread, ""))
                hub.last[thread] = json.dumps(
                    {
                        "answer": "ok",
                        "delegations": [
                            {"roomId": SQUAD, "brief": "sito"},
                            {"roomId": SQUAD, "brief": "Approva piano"},
                        ],
                    }
                )
                return
            original(agent, system, messages, thread, wait)

        hub.ask = ask
        coordinator.director = lambda: store.agents["esterno"]
        coordinator.director_chat("serve un sito")
        self.assertEqual(set(hub.specialists_called()), {"esterno"})
        self.assertEqual(store.ledger.rows, [])
        (item,) = inbox.pending()
        self.assertEqual(item.state, "pending")

    def test_a_changed_plan_is_refused_at_the_approval(self):
        inbox = OwnerInbox()
        coordinator, store, hub, _events = _coordinator(inbox=inbox)
        coordinator.room_chat(SQUAD, "sito nuovo")
        (item,) = inbox.pending()
        self.assertIn("2 passi in tutto", item.detail)
        coordinator._pending[SQUAD]["plan"].append({"agentId": "agente-c", "task": "altro"})
        _owner_ok(coordinator)
        self.assertEqual(hub.specialists_called(), [])
        self.assertIn("non è più valido", store.room_texts()[-1])

    def test_replacing_a_plan_takes_the_lock_once(self):
        coordinator, _store, _hub, _events = _coordinator(inbox=OwnerInbox())
        coordinator.room_chat(SQUAD, "sito nuovo")

        class _Counting:
            def __init__(self):
                self.lock, self.taken = threading.Lock(), 0

            def __enter__(self):
                self.taken += 1
                return self.lock.__enter__()

            def __exit__(self, *exc):
                return self.lock.__exit__(*exc)

        counting = _Counting()
        coordinator._pending_lock = counting
        coordinator.room_chat(SQUAD, "anzi, solo la pagina contatti")
        self.assertEqual(counting.taken, 1)


class TestOneLeadOneBusOneInbox(unittest.TestCase):
    def test_there_is_a_single_lead_agent_class(self):
        self.assertIs(agent_orchestrator.LeadAgent, lead_agent.LeadAgent)
        self.assertIs(execution_engine.LeadAgent, lead_agent.LeadAgent)
        package = pathlib.Path(lead_agent.__file__).parent
        owners = [
            path.name
            for path in package.rglob("*.py")
            if "class LeadAgent" in path.read_text(encoding="utf-8")
        ]
        self.assertEqual(owners, ["lead_agent.py"])

    def test_the_server_connects_the_existing_bus_and_inbox(self):
        from ryzhuk_os import server

        self.assertIs(server.ORGANIZATION.bus, server.GOVERNED_RUNTIME.bus)
        self.assertIs(server.ORGANIZATION.owner_inbox, server.cognitive_service.inbox)

    def test_agent_inboxes_use_the_same_bus(self):
        bus = _bus()
        coordinator, _store, _hub, _events = _coordinator(bus=bus)
        inbox = coordinator.inbox_for(SQUAD, "agente-a")
        self.assertIsInstance(inbox, AgentInbox)
        self.assertIs(inbox.bus, bus)

    def test_without_a_bus_the_inbox_is_refused_clearly(self):
        coordinator, _store, _hub, _events = _coordinator()
        with self.assertRaises(ValueError):
            coordinator.inbox_for(SQUAD, "agente-a")


class TestHandoffCopy(unittest.TestCase):
    def _handoff(self, bus, sender="agente-a", recipient="agente-b"):
        message = AgentMessage(
            type="handoff",
            sender=sender,
            recipient=recipient,
            summary="testo pronto, da controllare",
            project_id="sito",
            task_id="wo-1",
            artifact_refs=("artifact://testo",),
            requested_action="controlla il testo",
        )
        bus.publish(message)
        return message

    def test_a_handoff_is_visible_to_the_lead(self):
        bus = _bus()
        coordinator, _store, _hub, events = _coordinator(bus=bus)
        message = self._handoff(bus)
        lead_inbox = coordinator.inbox_for(SQUAD, LEAD)
        self.assertEqual([m.message_id for m in lead_inbox.copies()], [message.message_id])
        # in copia, non destinatario: il capo non puo' accettarlo al posto di B
        self.assertEqual(lead_inbox.list().messages, ())
        recipient = coordinator.inbox_for(SQUAD, "agente-b")
        self.assertEqual([m.message_id for m in recipient.list().messages], [message.message_id])
        (event,) = [e for e in events if e.get("kind") == "squad.agentMessage"]
        self.assertEqual(
            (event["channel"], event["squad_id"], event["agent_id"], event["to_agent_id"]),
            ("handoff", SQUAD, "agente-a", "agente-b"),
        )
        self.assertEqual(event["message_id"], message.message_id)

    def test_the_copy_is_not_visible_to_another_member(self):
        bus = _bus()
        coordinator, _store, _hub, _events = _coordinator(bus=bus)
        self._handoff(bus)
        other = coordinator.inbox_for(SQUAD, "agente-c")
        self.assertEqual(other.copies(), ())
        self.assertEqual(other.list().messages, ())

    def test_a_handoff_outside_the_squad_is_not_copied(self):
        bus = _bus()
        coordinator, _store, _hub, events = _coordinator(bus=bus)
        self._handoff(bus, sender="esterno", recipient="altro")
        self.assertEqual(coordinator.inbox_for(SQUAD, LEAD).copies(), ())
        self.assertFalse([e for e in events if e.get("kind") == "squad.agentMessage"])

    def test_a_member_handing_off_to_an_outsider_is_not_copied(self):
        bus = _bus()
        coordinator, _store, _hub, events = _coordinator(bus=bus)
        self._handoff(bus, sender="agente-a", recipient="esterno")
        self._handoff(bus, sender="esterno", recipient="agente-a")
        self.assertEqual(coordinator.inbox_for(SQUAD, LEAD).copies(), ())
        self.assertFalse([e for e in events if e.get("kind") == "squad.agentMessage"])

    def test_a_handoff_in_the_squad_project_is_copied(self):
        bus = _bus()
        coordinator, _store, _hub, _events = _coordinator(bus=bus)
        message = AgentMessage(
            type="handoff",
            sender="agente-a",
            recipient="esterno",
            summary="consegna",
            project_id="squad:" + SQUAD,
            artifact_refs=("artifact://testo",),
            requested_action="controlla",
        )
        bus.publish(message)
        copies = coordinator.inbox_for(SQUAD, LEAD).copies()
        self.assertEqual([m.message_id for m in copies], [message.message_id])

    def test_a_lead_handoff_needs_the_squad_in_its_project(self):
        bus = _bus()
        coordinator, store, _hub, events = _coordinator(bus=bus)
        other = {"id": "squadra-altra", "name": "Altra", "members": ["agente-b"]}
        store.rooms = lambda: [store.room_row, other]
        self._handoff(bus, sender="lead", recipient="agente-b")  # progetto «sito»: ambiguo
        self.assertFalse([e for e in events if e.get("kind") == "squad.agentMessage"])
        bus.publish(
            AgentMessage(
                type="handoff",
                sender="lead",
                recipient="agente-b",
                summary="consegna",
                project_id="squad:" + SQUAD,
                artifact_refs=("artifact://testo",),
                requested_action="controlla",
            )
        )
        squads = [e["squad_id"] for e in events if e.get("kind") == "squad.agentMessage"]
        self.assertEqual(squads, [SQUAD])

    def test_an_agent_inbox_without_copies_returns_nothing(self):
        bus = _bus()
        self._handoff(bus)
        self.assertEqual(AgentInbox(bus, "agente-a").copies(), ())

    def test_connecting_twice_does_not_duplicate_the_copy_event(self):
        bus = _bus()
        coordinator, _store, _hub, events = _coordinator(bus=bus)
        coordinator.connect(bus=bus)
        self._handoff(bus)
        self.assertEqual(len([e for e in events if e.get("kind") == "squad.agentMessage"]), 1)


if __name__ == "__main__":
    unittest.main()
