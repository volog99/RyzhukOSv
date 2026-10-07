"""T-006 criterio 4 e 5: decisioni del Cost Governor (RFC-003 §3.3)."""

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os import cost_governor, pricing
from ryzhuk_os.store import Store

# lunedi, in picco DeepSeek
PEAK = dt.datetime(2026, 9, 28, 2, 0, tzinfo=dt.timezone.utc)
OFF_PEAK = dt.datetime(2026, 9, 28, 12, 0, tzinfo=dt.timezone.utc)

_ORIGINAL_CALENDAR_PATH = pricing.CALENDAR_PATH


def setUpModule():
    # Isola questi test dal vero `data/pricing/calendar.json`: ogni lettura di
    # `cost_governor.estimate()` passa da `pricing.rates()`, che altrimenti
    # creerebbe/leggerebbe il file reale del repository.
    pricing.CALENDAR_PATH = Path(tempfile.mkdtemp()) / "calendar.json"


def tearDownModule():
    pricing.CALENDAR_PATH = _ORIGINAL_CALENDAR_PATH


def _store() -> Store:
    return Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")


class TestZeroBudget(unittest.TestCase):
    def test_a_paid_model_is_denied(self):
        store = _store()
        store.set_setting("modalita_costi", "zero_budget")
        result = cost_governor.estimate(
            store,
            cost_governor.GovernorRequest(
                provider="deepseek", model="deepseek-v4-pro", when=PEAK
            ),
        )
        self.assertEqual(result.decision, "deny")
        self.assertIn("zero_budget", result.reason)

    def test_a_free_local_model_is_allowed(self):
        store = _store()
        store.set_setting("modalita_costi", "zero_budget")
        result = cost_governor.estimate(
            store,
            cost_governor.GovernorRequest(
                provider="ollama", model="qwen3.5:9b", when=PEAK
            ),
        )
        self.assertEqual(result.decision, "allow")


class TestDailyCap(unittest.TestCase):
    def test_a_reached_cap_is_denied(self):
        store = _store()
        store.set_setting("tetto_giorno", 1.0)
        store.add_message(
            "agent:1",
            "agent",
            "Dora",
            "ciao",
            agent_id="a1",
            cost_usd=1.0,
            cost_source="listino",
            provider="anthropic",
            model="claude-sonnet-5",
        )
        result = cost_governor.estimate(
            store,
            cost_governor.GovernorRequest(
                provider="anthropic", model="claude-sonnet-5", when=OFF_PEAK
            ),
        )
        self.assertEqual(result.decision, "deny")
        self.assertIn("tetto", result.reason)

    def test_under_the_cap_is_allowed(self):
        store = _store()
        store.set_setting("tetto_giorno", 1.0)
        result = cost_governor.estimate(
            store,
            cost_governor.GovernorRequest(
                provider="anthropic", model="claude-sonnet-5", when=OFF_PEAK
            ),
        )
        self.assertEqual(result.decision, "allow")


class TestBudgetProtettoAsks(unittest.TestCase):
    def test_over_the_confirmation_threshold_asks(self):
        store = _store()
        store.set_setting("modalita_costi", "budget_protetto")
        store.set_setting("soglia_conferma_costo", 0.0000001)
        result = cost_governor.estimate(
            store,
            cost_governor.GovernorRequest(
                provider="anthropic", model="claude-sonnet-5", when=OFF_PEAK
            ),
        )
        self.assertEqual(result.decision, "ask")
        self.assertTrue(result.reason)

    def test_over_the_remaining_daily_budget_asks(self):
        store = _store()
        store.set_setting("modalita_costi", "budget_protetto")
        store.set_setting("tetto_giorno", 0.0000001)
        result = cost_governor.estimate(
            store,
            cost_governor.GovernorRequest(
                provider="anthropic",
                model="claude-sonnet-5",
                when=OFF_PEAK,
                estimated_tokens_in=100000,
                estimated_tokens_out=100000,
            ),
        )
        self.assertIn(result.decision, ("ask", "deny"))


class TestEscalationNeedsAReason(unittest.TestCase):
    def test_escalation_without_a_reason_is_denied(self):
        store = _store()
        result = cost_governor.estimate(
            store,
            cost_governor.GovernorRequest(
                provider="anthropic",
                model="claude-opus-5",
                when=OFF_PEAK,
                escalated=True,
            ),
        )
        self.assertEqual(result.decision, "deny")
        self.assertIn("escalation", result.reason)

    def test_escalation_with_a_reason_is_allowed(self):
        store = _store()
        result = cost_governor.estimate(
            store,
            cost_governor.GovernorRequest(
                provider="anthropic",
                model="claude-opus-5",
                when=OFF_PEAK,
                escalated=True,
                reason="il modello economico ha fallito due volte",
            ),
        )
        self.assertEqual(result.decision, "allow")


class TestMissedSavingInTheEstimate(unittest.TestCase):
    """Criterio 5: la finestra economica e il risparmio sono coerenti con
    `pricing.missed_saving` (50% per DeepSeek Pro in picco)."""

    def test_peak_estimate_reports_half_as_the_saving(self):
        store = _store()
        result = cost_governor.estimate(
            store,
            cost_governor.GovernorRequest(
                provider="deepseek",
                model="deepseek-v4-pro",
                when=PEAK,
                estimated_tokens_in=1_000_000,
                estimated_tokens_out=0,
            ),
        )
        self.assertAlmostEqual(
            float(result.saving), float(result.now_cost) * 0.5, places=4
        )

    def test_off_peak_estimate_has_no_saving(self):
        store = _store()
        result = cost_governor.estimate(
            store,
            cost_governor.GovernorRequest(
                provider="deepseek", model="deepseek-v4-pro", when=OFF_PEAK
            ),
        )
        self.assertEqual(result.saving, 0)


if __name__ == "__main__":
    unittest.main()
