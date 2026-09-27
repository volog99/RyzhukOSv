"""T-008b, punto 1: regressione su `test_what_happened_is_in_the_register`.

`Hub._call` scriveva l'audit del profilo comportamento con `note_action`, nello
stesso registro azioni testuale usato per "cosa un agente ha fatto" — e
`audit()` torna le righe piu' recenti prima, quindi la voce "behavior" di ogni
turno prezzato finiva sempre in cima, davanti a quella vera del turno
(`comandi`, ecc.). L'audit ora e' un'istanza serializzata del contratto
`rz.data.behavior_audit`, nella stessa riga (append-only) del `cost_ledger`
che il turno ha gia' scritto — mai nel registro azioni.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import unittest

from test_ryzhuk_os import FakeProvider, HubCase, _wait_for  # noqa: E402

from ryzhuk_os.contracts import decode_contract  # noqa: E402


class TestBehaviorAuditIsSerializedNotLogged(HubCase):
    def test_a_priced_turn_writes_a_serialized_audit_in_the_cost_ledger(self):
        self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora", provider="anthropic", model="claude-sonnet-5")
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: bool(self.store._rows("SELECT * FROM cost_ledger")), 5))
        rows = self.store._rows("SELECT * FROM cost_ledger")
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertTrue(row["behavior_profile"], "il profilo del proprietario deve risolversi")
        self.assertTrue(row["behavior_audit"])
        entry = decode_contract(json.loads(row["behavior_audit"]))
        self.assertEqual(entry.profile_used, row["behavior_profile"])
        self.assertEqual(entry.task_id, "agent:" + agent["id"])
        self.assertEqual(entry.model_used, "anthropic/claude-sonnet-5")
        self.assertEqual(entry.result, "ok")
        self.assertGreaterEqual(entry.cost_usd, 0.0)

    def test_the_action_register_is_not_polluted_by_the_behavior_audit(self):
        self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora", provider="anthropic", model="claude-sonnet-5")
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: bool(self.store._rows("SELECT * FROM cost_ledger")), 5))
        self.assertEqual(self.store.audit(kind="behavior"), [])


if __name__ == "__main__":
    unittest.main()
