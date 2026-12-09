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
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))


from test_ryzhuk_os import FakeProvider, HubCase, _wait_for  # noqa: E402

from ryzhuk_os.contracts import decode_contract  # noqa: E402

# Il profilo globale del proprietario (`data/behavior/owner_default.json`) non
# ha un default seminato: e' un file che il proprietario scrive di persona, e
# su una macchina appena clonata non c'e' ancora. Per non dipendere da quel
# file reale (ne' rischiare di scriverci sopra sulla macchina del
# proprietario), il test sostituisce `behavior_profile.load_owner_profile` con
# questo profilo isolato solo per la durata della chiamata.
_GLOBAL_OWNER_PROFILE = {
    "profile_id": "owner_default",
    "name": "Owner Default (fixture di test)",
    "scope": "global",
    "version": "1.0.0",
    "research_depth": "normal",
    "code_reuse_aggressiveness": "normal",
    "local_first": False,
    "paid_api_policy": "budget_limited",
    "confirmation_mode": "risky_only",
    "risk_tolerance": "normal",
    "speed_vs_quality": "balanced",
    "documentation_level": "normal",
    "testing_level": "normal",
    "search_sources": "allowlist",
    "sandbox_required": False,
    "reuse_requires_owner_confirmation": False,
    "max_sources_per_task": 15,
    "max_estimated_cost": 50.0,
    "stop_when_uncertain": False,
}


class TestBehaviorAuditIsSerializedNotLogged(HubCase):
    def setUp(self):
        super().setUp()
        # niente rete: tiktoken scaricherebbe l'encoding da un host esterno
        patcher = mock.patch("ryzhuk_os.hub._encoding", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_priced_turn_writes_a_serialized_audit_in_the_cost_ledger(self):
        self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora", provider="anthropic", model="claude-sonnet-5")
        with mock.patch(
            "ryzhuk_os.behavior_profile.load_owner_profile",
            return_value=_GLOBAL_OWNER_PROFILE,
        ):
            self.hub.say_to_agent(agent["id"], "ciao")
            self.assertTrue(
                _wait_for(lambda: bool(self.store._rows("SELECT * FROM cost_ledger")), 5)
            )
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
        # S02: la voce la scrive `settle`; l'audit dice la stessa cifra.
        self.assertAlmostEqual(entry.cost_usd, float(row["actual_cost"]), places=6)
        self.assertEqual(row["role"], "agent")
        self.assertEqual(row["escalated"], 0)
        self.assertEqual(row["task_id"], "")  # come su main: il thread sta nell'audit

    def test_the_action_register_is_not_polluted_by_the_behavior_audit(self):
        self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora", provider="anthropic", model="claude-sonnet-5")
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: bool(self.store._rows("SELECT * FROM cost_ledger")), 5))
        self.assertEqual(self.store.audit(kind="behavior"), [])


if __name__ == "__main__":
    unittest.main()
