"""Le rotte di sola lettura con dati riservati al proprietario.

`/api/ledger` restituisce le righe del registro firmato (chi ha fatto cosa, con
che modello) e `/api/cognitive/state` le voci in attesa dell'Owner Inbox.
Un operatore (utente non amministratore) non deve leggerle: stesso controllo
`is_admin()` delle altre rotte riservate (per esempio `GET /api/users`).
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

from test_ryzhuk_os import ServerCase  # noqa: E402


class TestOwnerOnlyReadRoutes(ServerCase):
    def _operator_session(self) -> str:
        self.server_module._ensure_admin()
        self.call(
            "POST",
            "/api/users",
            {"username": "staff_rotte", "password": "pw", "role": "operator"},
        )
        _, login = self.call(
            "POST", "/api/login", {"username": "staff_rotte", "password": "pw"}, token=False
        )
        return login["token"]

    def test_ledger_is_refused_to_an_operator(self):
        status, body = self.call("GET", "/api/ledger", token=self._operator_session())
        self.assertEqual(status, 403)
        self.assertNotIn("rows", body)

    def test_cognitive_state_is_refused_to_an_operator(self):
        status, body = self.call("GET", "/api/cognitive/state", token=self._operator_session())
        self.assertEqual(status, 403)
        self.assertNotIn("inbox", body)

    def test_audit_is_refused_to_an_operator(self):
        status, body = self.call("GET", "/api/audit", token=self._operator_session())
        self.assertEqual(status, 403)
        self.assertNotIn("audit", body)

    def test_traces_are_refused_to_an_operator(self):
        status, body = self.call("GET", "/api/traces", token=self._operator_session())
        self.assertEqual(status, 403)
        self.assertNotIn("traces", body)

    def test_one_trace_is_refused_to_an_operator(self):
        status, body = self.call("GET", "/api/traces/abc123", token=self._operator_session())
        self.assertEqual(status, 403)
        self.assertNotIn("spans", body)

    def test_otel_traces_are_refused_to_an_operator(self):
        status, body = self.call("GET", "/api/otel/traces", token=self._operator_session())
        self.assertEqual(status, 403)
        self.assertNotIn("otel", body)

    def test_otel_export_is_refused_to_an_operator_and_sends_nothing(self):
        telemetry = self.server_module.telemetry
        with mock.patch.object(telemetry, "export") as export:
            status, body = self.call(
                "POST",
                "/api/otel/export",
                {"endpoint": "http://collettore-operatore.example:4318"},
                token=self._operator_session(),
            )
        self.assertEqual(status, 403)
        self.assertNotIn("sent", body)
        export.assert_not_called()

    def test_the_owner_still_exports_traces(self):
        telemetry = self.server_module.telemetry
        result = {"sent": 0, "status": 200, "endpoint": "http://localhost:4318/v1/traces"}
        with mock.patch.object(telemetry, "export", return_value=result) as export:
            status, body = self.call(
                "POST", "/api/otel/export", {"endpoint": "http://localhost:4318"}
            )
        self.assertEqual(status, 200)
        self.assertEqual(body, result)
        export.assert_called_once()

    def test_the_owner_still_reads_audit_and_traces(self):
        for path in ("/api/audit", "/api/traces", "/api/otel/traces"):
            status, _ = self.call("GET", path)
            self.assertEqual(status, 200, path)

    def test_the_owner_still_reads_the_ledger(self):
        status, body = self.call("GET", "/api/ledger")
        self.assertEqual(status, 200)
        self.assertIn("rows", body)

    def test_the_owner_still_reads_the_cognitive_state(self):
        status, body = self.call("GET", "/api/cognitive/state")
        self.assertEqual(status, 200)
        self.assertIn("inbox", body)


class TestPanelIsFilteredForAnOperator(ServerCase):
    """`/api/panel` serve anche all'operatore: audit, attese e proposte solo dei suoi agenti."""

    def setUp(self) -> None:
        super().setUp()
        server = self.server_module
        server._ensure_admin()
        self.call(
            "POST",
            "/api/users",
            {"username": "staff_pannello", "password": "pw", "role": "operator"},
        )
        _, login = self.call(
            "POST", "/api/login", {"username": "staff_pannello", "password": "pw"}, token=False
        )
        self.session = login["token"]
        operator = next(u for u in server.STORE.users() if u["username"] == "staff_pannello")
        store = server.STORE
        self.mine = store.add_agent(name="Mio", owner=operator["id"])
        self.other = store.add_agent(name="Altrui", owner="qualcun-altro")
        for agent in (self.mine, self.other):
            store.note_action("prova_pannello", "ok", agent=agent, detail=agent["name"])
            store.add_proposal(agent["id"], agent["name"], "a.py", "x", "y", "perche'", "diff")
        self.waiting = [
            {"id": "w1", "agentId": self.mine["id"], "agentName": "Mio"},
            {"id": "w2", "agentId": self.other["id"], "agentName": "Altrui"},
        ]

    def _panel(self, token=None):
        with mock.patch.object(self.server_module.HUB.gate, "waiting", return_value=self.waiting):
            if token is None:
                return self.call("GET", "/api/panel")
            return self.call("GET", "/api/panel", token=token)

    def test_the_operator_sees_only_rows_of_their_agents(self):
        status, body = self._panel(self.session)
        self.assertEqual(status, 200)
        for key in ("audit", "waiting", "proposals"):
            ids = {row["agentId"] for row in body[key]}
            self.assertNotIn(self.other["id"], ids, key)
            self.assertIn(self.mine["id"], ids, key)

    def test_the_operator_sees_only_proposals_of_their_agents(self):
        status, body = self.call("GET", "/api/proposals", token=self.session)
        self.assertEqual(status, 200)
        ids = {row["agentId"] for row in body["proposals"]}
        self.assertIn(self.mine["id"], ids)
        self.assertNotIn(self.other["id"], ids)

    def test_the_operator_state_has_only_waiting_of_their_agents(self):
        with mock.patch.object(self.server_module.HUB.gate, "waiting", return_value=self.waiting):
            status, body = self.call("GET", "/api/state", token=self.session)
        self.assertEqual(status, 200)
        self.assertEqual([w["agentId"] for w in body["waiting"]], [self.mine["id"]])

    def test_the_operator_cannot_act_on_the_owner_inbox(self):
        status, body = self.call(
            "POST", "/api/cognitive/inbox/voce-1/deny", {"hash": ""}, token=self.session
        )
        self.assertEqual(status, 403)
        self.assertNotIn("item", body)

    def test_the_operator_sees_rows_of_a_shared_agent_but_not_of_a_private_one(self):
        store = self.server_module.STORE
        shared = store.add_agent(name="Condiviso", owner="qualcun-altro", shared=True)
        store.note_action("prova_pannello", "ok", agent=shared, detail="Condiviso")
        store.add_proposal(shared["id"], "Condiviso", "b.py", "x", "y", "perche'", "diff")
        self.waiting.append({"id": "w3", "agentId": shared["id"], "agentName": "Condiviso"})
        status, body = self._panel(self.session)
        self.assertEqual(status, 200)
        for key in ("audit", "waiting", "proposals"):
            ids = {row["agentId"] for row in body[key]}
            self.assertIn(shared["id"], ids, key)
            self.assertNotIn(self.other["id"], ids, key)
        with mock.patch.object(self.server_module.HUB.gate, "waiting", return_value=self.waiting):
            status, state = self.call("GET", "/api/state", token=self.session)
        self.assertEqual(status, 200)
        self.assertEqual({w["agentId"] for w in state["waiting"]}, {self.mine["id"], shared["id"]})

    def test_the_owner_still_sees_everything(self):
        status, body = self._panel()
        self.assertEqual(status, 200)
        for key in ("audit", "waiting", "proposals"):
            ids = {row["agentId"] for row in body[key]}
            self.assertIn(self.other["id"], ids, key)


class TestOperatorInterfaceHidesOwnerPages(ServerCase):
    """Le pagine che leggono rotte riservate non si mostrano all'operatore (niente 403 a vuoto)."""

    def test_owner_only_pages_are_listed_in_the_interface(self):
        html = (Path(__file__).parent.parent / "ryzhuk_os" / "web" / "index.html").read_text(
            encoding="utf-8"
        )
        line = next(row for row in html.splitlines() if "const SOLO_AMMINISTRATORE" in row)
        for page in ("utenti", "firmato", "tracce", "cognitive"):
            self.assertIn(f"'{page}'", line)
        self.assertFalse("p[0] !== 'utenti'" in html)
        self.assertFalse("pag === 'utenti'" in html)
        self.assertTrue("!paginaVisibile(pagina)" in html)  # anche la navigazione diretta (#/...)
