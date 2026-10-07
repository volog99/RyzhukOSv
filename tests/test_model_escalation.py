"""T-008: l'escalation verso un modello piu' costoso scelta apposta.

Punto aperto di T-006: il percorso reale e' un cambio di modello richiesto
esplicitamente (`PATCH /api/agents/{id}` -> `Hub.check_model_escalation`), mai
il failover automatico per errore del provider (quello resta in `Hub._call`,
marcato da `usage.get('riserva')` e non tocca questa regola).
"""

import tempfile
import unittest
from pathlib import Path

from ryzhuk_os import cost_governor, hub, pricing
from ryzhuk_os.store import Store

_ORIGINAL_CALENDAR_PATH = pricing.CALENDAR_PATH


def setUpModule():
    pricing.CALENDAR_PATH = Path(tempfile.mkdtemp()) / "calendar.json"


def tearDownModule():
    pricing.CALENDAR_PATH = _ORIGINAL_CALENDAR_PATH


def _hub() -> "hub.Hub":
    store = Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")
    return hub.Hub(store, lambda _message: None)


class TestIsMoreCostly(unittest.TestCase):
    def test_upgrading_to_a_pricier_model_is_detected(self):
        self.assertTrue(
            cost_governor.is_more_costly(
                "anthropic", "claude-sonnet-5", "anthropic", "claude-opus-5"
            )
        )

    def test_downgrading_is_not_an_escalation(self):
        self.assertFalse(
            cost_governor.is_more_costly(
                "anthropic", "claude-opus-5", "anthropic", "claude-sonnet-5"
            )
        )

    def test_the_same_model_is_not_an_escalation(self):
        self.assertFalse(
            cost_governor.is_more_costly(
                "anthropic", "claude-sonnet-5", "anthropic", "claude-sonnet-5"
            )
        )


class TestModelChangeEscalation(unittest.TestCase):
    def test_switching_to_a_pricier_model_without_a_reason_is_denied(self):
        agent = {"id": "a1", "provider": "anthropic", "model": "claude-sonnet-5"}
        denial = _hub().check_model_escalation(agent, "anthropic", "claude-opus-5")
        self.assertIn("escalation", denial)

    def test_switching_to_a_pricier_model_with_a_reason_is_allowed(self):
        agent = {"id": "a1", "provider": "anthropic", "model": "claude-sonnet-5"}
        denial = _hub().check_model_escalation(
            agent,
            "anthropic",
            "claude-opus-5",
            reason="richiesta esplicita del proprietario",
        )
        self.assertEqual(denial, "")

    def test_switching_to_a_cheaper_model_needs_no_reason(self):
        agent = {"id": "a1", "provider": "anthropic", "model": "claude-opus-5"}
        denial = _hub().check_model_escalation(agent, "anthropic", "claude-sonnet-5")
        self.assertEqual(denial, "")

    def test_the_same_model_is_not_an_escalation_either(self):
        agent = {"id": "a1", "provider": "anthropic", "model": "claude-sonnet-5"}
        denial = _hub().check_model_escalation(agent, "anthropic", "claude-sonnet-5")
        self.assertEqual(denial, "")

    def test_an_agent_without_a_model_yet_has_nothing_to_escalate_from(self):
        agent = {"id": "a1", "provider": "", "model": ""}
        denial = _hub().check_model_escalation(agent, "anthropic", "claude-opus-5")
        self.assertEqual(denial, "")


if __name__ == "__main__":
    unittest.main()
