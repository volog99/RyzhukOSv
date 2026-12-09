"""Privacy, riga 1 della sez. 2bis (S01): la chiave API non finisce nei log ne' nel ledger.

Una chiave finta e riconoscibile (la «sentinella») sta nel vault; un agente la
usa per una chiamata che passa dalla porta dei costi. Dopo, la sentinella non
deve comparire nei log catturati, nel registro firmato ne' nel registro costi.
"""

from __future__ import annotations

import logging
import tempfile
import time
import unittest
from pathlib import Path

from ryzhuk_os import cost_governor, pricing, providers
from ryzhuk_os.hub import Hub
from ryzhuk_os.store import Store

SENTINEL = "sk-SENTINELLA-0000-non-deve-uscire-mai"

_ORIGINAL_CALENDAR_PATH = pricing.CALENDAR_PATH


def setUpModule():
    pricing.CALENDAR_PATH = Path(tempfile.mkdtemp()) / "calendar.json"


def tearDownModule():
    pricing.CALENDAR_PATH = _ORIGINAL_CALENDAR_PATH


class _FakeModel:
    """Riceve la chiave come farebbe un fornitore vero e risponde con un uso finto."""

    def __init__(self):
        self.secrets: list[str] = []

    def __call__(
        self, agent, secret, system, messages, on_chunk, cancelled=lambda: False, register=None
    ):
        self.secrets.append(secret)
        on_chunk("fatto")
        return {"tokensIn": 120, "tokensOut": 40}


class TestTheKeyNeverLeaks(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.store = Store(self.folder / "hub.sqlite3")
        self.addCleanup(cost_governor.forget_reservations, self.store)
        credential = self.store.add_credential("anthropic", "principale", SENTINEL)
        self.agent = self.store.add_agent(
            name="Dora",
            kind="api",
            provider="anthropic",
            model="claude-opus-5",
            credentialId=credential["id"],
        )
        self.fake = _FakeModel()
        original_run = providers.run
        providers.run = self.fake
        self.addCleanup(setattr, providers, "run", original_run)

    def _everything_written(self, logs: list[str]) -> str:
        ledger_text = (self.folder / "registro.log").read_text(encoding="utf-8")
        rows = self.store._db.execute("SELECT * FROM cost_ledger").fetchall()
        cost_text = "\n".join(repr(tuple(row)) for row in rows)
        return "\n".join(logs) + "\n" + ledger_text + "\n" + cost_text

    def test_guard_and_settle_never_write_the_key(self):
        with self.assertLogs(level=logging.DEBUG) as captured:
            logging.getLogger("ryzhuk_os").debug("inizio prova")
            request = cost_governor.GovernorRequest(
                provider="anthropic", model="claude-opus-5", detail=self.agent["name"]
            )
            reservation = cost_governor.guard(self.store, request, agent=self.agent)
            usage = {"tokensIn": 10, "tokensOut": 5, "apiKey": SENTINEL, "headers": SENTINEL}
            cost_governor.settle(reservation, usage)
            self.store.set_setting("governor.monthly_cap_eur", 0)
            denied = cost_governor.guard(self.store, request, agent=self.agent)
        self.assertEqual(denied.decision, "deny")
        written = self._everything_written(captured.output)
        self.assertIn(reservation.id, written)
        self.assertNotIn(SENTINEL, written)

    def test_a_real_hub_turn_uses_the_key_but_never_writes_it(self):
        hub = Hub(self.store, lambda _event: None)
        with self.assertLogs(level=logging.DEBUG) as captured:
            logging.getLogger("ryzhuk_os").debug("inizio prova")
            hub.say_to_agent(self.agent["id"], "ciao")
            thread = "agent:" + self.agent["id"]
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and len(self.store.messages(thread)) < 2:
                time.sleep(0.05)
        self.assertEqual(self.fake.secrets, [SENTINEL])
        written = self._everything_written(captured.output)
        self.assertIn("costo", written)
        self.assertNotIn(SENTINEL, written)


if __name__ == "__main__":
    unittest.main()
