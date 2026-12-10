"""S14b: il server della plancia della squadra.

- caso 19: pausa globale (`Gate.paused`) e pausa per agente (`LeadAgent.pause_agent`);
- token proprio del pannello: «Approva piano» passa solo con il cookie del pannello,
  mai con il token dato ai client MCP;
- rotte della chat della squadra, delle conversazioni tra agenti (sola lettura), delle
  bacheche e delle copie dei passaggi al capo-squadra.

Modelli finti, archivio temporaneo: niente rete, niente token.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_room_chat import LEAD, _coordinator, _owner_ok  # noqa: E402
from test_ryzhuk_os import ServerCase  # noqa: E402

from ryzhuk_os import squad_panel  # noqa: E402
from ryzhuk_os.agent_message_bus import AgentMessage  # noqa: E402
from ryzhuk_os.gate import Gate  # noqa: E402
from ryzhuk_os.lead_agent import LeadAgent  # noqa: E402
from ryzhuk_os.store import Store  # noqa: E402


def _store() -> Store:
    return Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")


def _agent(agent_id: str) -> dict:
    return {"id": agent_id, "name": agent_id, "enabled": True, "params": {}}


# ----------------------------------------------------------------- caso 19: pausa


class TestPause(unittest.TestCase):
    def setUp(self):
        self.store = _store()
        self.gate = Gate(self.store, lambda _message: None)
        self.lead = LeadAgent()
        self.pauses = squad_panel.AgentPauses(self.store, self.lead)
        self.gate.agent_paused = self.pauses.is_paused

    def test_the_global_pause_stops_everyone(self):
        self.store.set_setting("pausa", True)
        allowed, why = self.gate.may_start(_agent("a"))
        self.assertFalse(allowed)
        self.assertIn("tutto fermo", why)

    def test_pausing_one_agent_stops_only_that_agent(self):
        self.assertTrue(self.pauses.set("a", True))
        self.assertEqual(self.lead.lifecycle.orchestration_state("a").value, "paused")
        allowed, why = self.gate.may_start(_agent("a"))
        self.assertFalse(allowed)
        self.assertIn("in pausa", why)
        self.assertEqual(self.gate.may_start(_agent("b")), (True, ""))

    def test_resuming_lets_the_agent_work_again(self):
        self.pauses.set("a", True)
        self.assertTrue(self.pauses.set("a", False))
        self.assertEqual(self.gate.may_start(_agent("a")), (True, ""))
        self.assertFalse(self.lead.agent_paused("a"))
        # torna allo stato di prima della pausa, non diventa attivo da solo
        self.assertEqual(self.lead.lifecycle.orchestration_state("a").value, "inactive")

    def test_setting_the_same_state_twice_changes_nothing(self):
        self.assertFalse(self.pauses.set("a", False))
        self.pauses.set("a", True)
        self.assertFalse(self.pauses.set("a", True))

    def test_a_restart_keeps_the_agent_paused(self):
        self.pauses.set("a", True)
        lead = LeadAgent()
        again = squad_panel.AgentPauses(self.store, lead)
        self.assertTrue(again.is_paused("a"))
        self.assertTrue(lead.agent_paused("a"))
        self.assertEqual(again.paused_ids(), ["a"])

    def test_empty_values_break_nothing(self):
        self.assertFalse(self.pauses.is_paused(""))
        self.assertFalse(self.pauses.is_paused(None))
        with self.assertRaises(ValueError):
            self.pauses.set("", True)
        self.store.set_setting(squad_panel.PAUSED_AGENTS_SETTING, "rotto")
        self.assertEqual(squad_panel.AgentPauses(self.store, LeadAgent()).paused_ids(), [])
        gate = Gate(self.store, lambda _message: None)
        self.assertEqual(gate.may_start(_agent("a")), (True, ""))  # senza aggancio

    def test_a_disabled_agent_is_not_resumed(self):
        self.lead.disable_agent("a", "sostituito")
        with self.assertRaises(ValueError):
            self.pauses.set("a", True)

    def test_in_the_squad_the_paused_agent_stops_and_the_others_continue(self):
        coordinator, _fake, hub, _events = _coordinator()
        hub.gate = self.gate
        self.pauses.set("agente-a", True)
        coordinator.room_chat("squadra-sito", "sito nuovo")
        _owner_ok(coordinator)
        self.assertEqual(hub.specialists_called(), ["agente-b"])


# ----------------------------------------------------------------- token del pannello


class TestPanelToken(unittest.TestCase):
    def test_the_cookie_matches_only_its_own_value(self):
        token = squad_panel.PanelToken()
        cookie = token.cookie(8765)
        name_value = cookie.split(";", 1)[0]
        self.assertTrue(name_value.startswith("rz_panel_8765="))
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertTrue(token.matches("altro=1; " + name_value, 8765))
        self.assertFalse(token.matches(name_value, 9999))  # altra porta, altro server
        self.assertFalse(squad_panel.PanelToken().matches(name_value, 8765))

    def test_empty_or_broken_cookies_never_match(self):
        token = squad_panel.PanelToken()
        for header in (None, "", "rz_panel_8765=", 'rz_panel_8765="', ";;;", "=x"):
            self.assertFalse(token.matches(header, 8765), header)

    def test_rotation_invalidates_the_old_cookie(self):
        token = squad_panel.PanelToken()
        old = token.cookie(8765).split(";", 1)[0]
        token.rotate()
        self.assertFalse(token.matches(old, 8765))

    def test_only_a_browser_navigation_gets_the_cookie(self):
        self.assertTrue(squad_panel.browser_navigation({"Sec-Fetch-Dest": "document"}))
        self.assertFalse(squad_panel.browser_navigation({"Sec-Fetch-Dest": "empty"}))
        self.assertFalse(squad_panel.browser_navigation({}))
        self.assertFalse(squad_panel.browser_navigation(None))


# ----------------------------------------------------------------- server


class SquadServerCase(ServerCase):
    def setUp(self):
        server = self.server_module
        server._ensure_admin()
        store = server.STORE
        self.lead = store.add_agent(name="Capo")
        self.member = store.add_agent(name="Scrittore")
        self.outsider = store.add_agent(name="Esterno")
        room = store.add_room("Sito", "", "manual", "")
        store.set_room_members(room["id"], [self.lead["id"], self.member["id"]])
        server.ORGANIZATION.configure_room_lead(room["id"], self.lead["id"])
        self.room = store.room(room["id"])

    def request(self, method, path, payload=None, *, token=True, headers=None):
        """Come `call`, con intestazioni in piu'; restituisce anche le intestazioni."""
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        if data:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("X-Hub-Token", self.server_module.TOKEN)
        for name, value in (headers or {}).items():
            req.add_header(name, value)
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                raw = response.read().decode("utf-8")
                status, got = response.status, response.headers
        except urllib.error.HTTPError as error:
            try:
                raw, status, got = error.read().decode("utf-8"), error.code, error.headers
            finally:
                error.close()
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            body = raw
        return status, body, got

    def panel_cookie(self) -> str:
        """Il cookie che il browser riceve aprendo la plancia."""
        status, _body, headers = self.request(
            "GET", "/", token=False, headers={"Sec-Fetch-Dest": "document"}
        )
        self.assertEqual(status, 200)
        cookie = headers.get("Set-Cookie") or ""
        self.assertTrue(cookie.startswith("rz_panel_"), cookie)
        return cookie.split(";", 1)[0]


class TestPanelTokenRoutes(SquadServerCase):
    def _approve_calls(self, method, path, payload, headers=None):
        calls = []

        def room_chat(room_id, text, attachments=None, **kwargs):
            calls.append((room_id, text, kwargs))
            return {"ok": True}

        server = self.server_module
        with mock.patch.object(server.ORGANIZATION, "room_chat", side_effect=room_chat):
            status, body, _headers = self.request(method, path, payload, headers=headers)
        return status, body, calls

    def test_the_mcp_token_never_approves_a_plan_in_chat(self):
        status, _body, calls = self._approve_calls(
            "POST",
            f"/api/rooms/{self.room['id']}/say",
            {"text": "Approva piano", "planHash": "abc"},
        )
        self.assertEqual(status, 200)
        ((_room, _text, kwargs),) = calls
        self.assertFalse(kwargs["from_owner"])

    def test_a_refused_chat_ok_says_to_reload_the_panel(self):
        status, body, _headers = self.request(
            "POST", f"/api/rooms/{self.room['id']}/say", {"text": "Approva piano"}
        )
        self.assertEqual(status, 400)
        self.assertIn("solo il capo approva", body["error"])
        self.assertIn("ricarica la pagina", body["error"])

    def test_other_chat_errors_do_not_say_to_reload_the_panel(self):
        server = self.server_module
        with mock.patch.object(
            server.ORGANIZATION, "room_chat", return_value={"error": "squadra occupata"}
        ):
            status, body, _headers = self.request(
                "POST", f"/api/rooms/{self.room['id']}/say", {"text": "ciao"}
            )
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "squadra occupata")

    def test_the_mcp_token_is_refused_by_the_approval_route(self):
        status, body, calls = self._approve_calls(
            "POST", f"/api/squads/{self.room['id']}/plan/approve", {"planHash": "abc"}
        )
        self.assertEqual(status, 403)
        self.assertIn("pannello", body["error"])
        self.assertEqual(calls, [])

    def test_the_panel_cookie_approves_the_plan_shown(self):
        cookie = self.panel_cookie()
        status, _body, calls = self._approve_calls(
            "POST",
            f"/api/squads/{self.room['id']}/plan/approve",
            {"planHash": "abc"},
            headers={"Cookie": cookie},
        )
        self.assertEqual(status, 200)
        ((room_id, text, kwargs),) = calls
        self.assertEqual((room_id, text), (self.room["id"], "Approva piano"))
        self.assertEqual((kwargs["from_owner"], kwargs["plan_hash"]), (True, "abc"))

    def test_the_panel_cookie_makes_the_chat_ok_count(self):
        cookie = self.panel_cookie()
        _status, _body, calls = self._approve_calls(
            "POST",
            f"/api/rooms/{self.room['id']}/say",
            {"text": "Approva piano", "planHash": "abc"},
            headers={"Cookie": cookie},
        )
        self.assertTrue(calls[0][2]["from_owner"])

    def test_the_cookie_alone_is_not_enough(self):
        cookie = self.panel_cookie()
        status, _body, _headers = self.request(
            "POST",
            f"/api/squads/{self.room['id']}/plan/approve",
            {"planHash": "abc"},
            token=False,
            headers={"Cookie": cookie},
        )
        self.assertEqual(status, 403)

    def test_an_approval_needs_the_plan_hash(self):
        cookie = self.panel_cookie()
        status, _body, calls = self._approve_calls(
            "POST",
            f"/api/squads/{self.room['id']}/plan/approve",
            {"planHash": "  "},
            headers={"Cookie": cookie},
        )
        self.assertEqual(status, 400)
        self.assertEqual(calls, [])

    def test_a_program_without_browser_headers_gets_no_cookie(self):
        _status, _body, headers = self.request("GET", "/", token=False)
        self.assertIsNone(headers.get("Set-Cookie"))

    def test_the_inbox_does_not_approve_a_squad_plan_with_the_mcp_token(self):
        status, body, _headers = self.request(
            "POST", "/api/cognitive/inbox/squad-plan-abc/approve", {"hash": "x"}
        )
        self.assertEqual(status, 403)
        self.assertIn("pannello", body["error"])
        # rifiutare o rimandare resta possibile: non fa partire niente
        status, _body, _headers = self.request(
            "POST", "/api/cognitive/inbox/squad-plan-abc/deny", {"hash": "x"}
        )
        self.assertNotEqual(status, 403)


class TestSquadRoutes(SquadServerCase):
    def test_the_chat_view_has_lead_messages_plan_and_pauses(self):
        store = self.server_module.STORE
        store.add_message("room:" + self.room["id"], "user", "Operatore", "sito nuovo")
        status, body, _h = self.request("GET", f"/api/squads/{self.room['id']}/chat")
        self.assertEqual(status, 200)
        self.assertEqual(body["squadId"], self.room["id"])
        self.assertEqual(body["lead"]["id"], self.lead["id"])
        self.assertEqual([m["text"] for m in body["messages"]], ["sito nuovo"])
        self.assertIsNone(body["pendingPlan"])
        self.assertFalse(body["paused"])
        self.assertEqual(
            {a["id"]: a["paused"] for a in body["agents"]},
            {self.lead["id"]: False, self.member["id"]: False},
        )

    def test_an_unknown_squad_is_404_everywhere(self):
        for path in ("chat", "conversations", "boards", "handoffs"):
            status, _body, _h = self.request("GET", f"/api/squads/abcdef0123/{path}")
            self.assertEqual(status, 404, path)

    def test_conversations_between_agents_are_read_only_and_filtered(self):
        store = self.server_module.STORE
        prefix = "organization.internal."
        room_id = self.room["id"]
        store.add_message(prefix + "lead-plan:" + room_id, "assistant", "Capo", "piano")
        store.add_message(
            prefix + "work:" + room_id + ":" + self.member["id"], "user", "Org", "scrivi"
        )
        store.add_message(prefix + "work:altra:" + self.member["id"], "user", "Org", "fuori")
        status, body, _h = self.request("GET", f"/api/squads/{room_id}/conversations")
        self.assertEqual(status, 200)
        texts = sorted(m["text"] for c in body["conversations"] for m in c["messages"])
        self.assertEqual(texts, ["piano", "scrivi"])
        status, body, _h = self.request(
            "GET", f"/api/squads/{room_id}/conversations?agent={self.member['id']}"
        )
        self.assertEqual([c["agentId"] for c in body["conversations"]], [self.member["id"]])
        status, _body, _h = self.request(
            "POST", f"/api/squads/{room_id}/conversations", {"text": "x"}
        )
        self.assertEqual(status, 404)  # sola lettura: nessuna rotta di scrittura

    def test_boards_are_empty_until_the_archive_exists(self):
        status, body, _h = self.request("GET", f"/api/squads/{self.room['id']}/boards")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"posts": [], "archive": False})

    def test_handoff_copies_reach_the_panel(self):
        bus = self.server_module.ORGANIZATION.bus
        message = AgentMessage(
            type="handoff",
            sender=self.member["id"],
            recipient=self.lead["id"],
            summary="testo pronto",
            project_id="sito",
            task_id="wo-1",
            requested_action="controlla",
        )
        bus.publish(message)
        status, body, _h = self.request("GET", f"/api/squads/{self.room['id']}/handoffs")
        self.assertEqual(status, 200)
        ids = [h["message_id"] for h in body["handoffs"]]
        self.assertIn(message.message_id, ids)

    def test_a_squad_without_lead_has_no_handoffs(self):
        store = self.server_module.STORE
        room = store.add_room("Vuota", "", "manual", "")
        status, body, _h = self.request("GET", f"/api/squads/{room['id']}/handoffs")
        self.assertEqual((status, body["handoffs"]), (200, []))
        status, body, _h = self.request("GET", f"/api/squads/{room['id']}/chat")
        self.assertEqual((status, body["lead"], body["agents"]), (200, None, []))

    def test_pause_and_resume_one_agent(self):
        server = self.server_module
        path = f"/api/squads/{self.room['id']}/agents/{self.member['id']}/pause"
        status, body, _h = self.request("POST", path, {"paused": True})
        self.assertEqual((status, body["paused"]), (200, True))
        allowed, _why = server.HUB.gate.may_start(server.STORE.agent(self.member["id"]))
        self.assertFalse(allowed)
        lead_ok, _why = server.HUB.gate.may_start(server.STORE.agent(self.lead["id"]))
        self.assertTrue(lead_ok)
        # riprendere un agente fermato si fa solo dal pannello
        status, _body, _h = self.request("POST", path, {"paused": False})
        self.assertEqual(status, 403)
        status, body, _h = self.request(
            "POST", path, {"paused": False}, headers={"Cookie": self.panel_cookie()}
        )
        self.assertEqual((status, body["paused"]), (200, False))
        kinds = [row["kind"] for row in server.STORE.audit(limit=20)]
        self.assertIn("squadra", kinds)

    def test_pause_rejects_an_agent_outside_the_squad_and_bad_values(self):
        base = f"/api/squads/{self.room['id']}/agents/"
        status, _body, _h = self.request("POST", base + self.outsider["id"] + "/pause", {})
        self.assertEqual(status, 400)
        status, _body, _h = self.request(
            "POST", base + self.member["id"] + "/pause", {"paused": "si"}
        )
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
