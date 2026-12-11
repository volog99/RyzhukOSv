"""Le rotte di sola lettura con dati riservati al proprietario.

`/api/ledger` restituisce le righe del registro firmato (chi ha fatto cosa, con
che modello) e `/api/cognitive/state` le voci in attesa dell'Owner Inbox.
Un operatore (utente non amministratore) non deve leggerle: stesso controllo
`is_admin()` delle altre rotte riservate (per esempio `GET /api/users`).
"""

from __future__ import annotations

import sys
from pathlib import Path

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

    def test_the_owner_still_reads_the_ledger(self):
        status, body = self.call("GET", "/api/ledger")
        self.assertEqual(status, 200)
        self.assertIn("rows", body)

    def test_the_owner_still_reads_the_cognitive_state(self):
        status, body = self.call("GET", "/api/cognitive/state")
        self.assertEqual(status, 200)
        self.assertIn("inbox", body)
