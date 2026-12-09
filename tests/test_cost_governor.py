"""T-006 criterio 4 e 5: decisioni del Cost Governor (RFC-003 §3.3)."""

import datetime as dt
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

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
            cost_governor.GovernorRequest(provider="deepseek", model="deepseek-v4-pro", when=PEAK),
        )
        self.assertEqual(result.decision, "deny")
        self.assertIn("zero_budget", result.reason)

    def test_a_free_local_model_is_allowed(self):
        store = _store()
        store.set_setting("modalita_costi", "zero_budget")
        result = cost_governor.estimate(
            store,
            cost_governor.GovernorRequest(provider="ollama", model="qwen3.5:9b", when=PEAK),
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
        self.assertAlmostEqual(float(result.saving), float(result.now_cost) * 0.5, places=4)

    def test_off_peak_estimate_has_no_saving(self):
        store = _store()
        result = cost_governor.estimate(
            store,
            cost_governor.GovernorRequest(
                provider="deepseek", model="deepseek-v4-pro", when=OFF_PEAK
            ),
        )
        self.assertEqual(result.saving, 0)


# --------------------------------------------- S01: porta unica dei costi

LISTED = ("anthropic", "claude-opus-5")  # 5/25 $ per milione: 800/400 token = 0.014 $
UNKNOWN = ("deepseek", "modello-inventato")


def _request(provider_model=LISTED, **overrides) -> cost_governor.GovernorRequest:
    provider, model = provider_model
    return cost_governor.GovernorRequest(provider=provider, model=model, **overrides)


def _cost_rows(store: Store) -> list[dict]:
    return [row for row in store.ledger.read(limit=500) if row.get("action") == "costo"]


class GuardCase(unittest.TestCase):
    def setUp(self):
        self.store = _store()
        self.addCleanup(cost_governor.forget_reservations, self.store)


class TestMonthlyCap(GuardCase):
    def test_a_reservation_over_the_cap_is_denied_before_the_call(self):
        self.store.set_setting("governor.monthly_cap_eur", 0.02)
        self.store.add_message(
            "agent:x", "agent", "Dora", "ok", cost_usd=0.01, cost_source="listino"
        )
        reservation = cost_governor.guard(self.store, _request())
        self.assertEqual(reservation.decision, "deny")
        self.assertIn("tetto del mese", reservation.reason)
        denied = [r for r in self.store.ledger.read(50) if r["action"] == "costo: riserva"]
        self.assertEqual([r["outcome"] for r in denied], ["deny"])
        with self.assertRaises(cost_governor.CostGateError):
            cost_governor.settle(reservation, {"tokensIn": 1, "tokensOut": 1})

    def test_under_the_cap_is_allowed_and_the_open_reservation_counts(self):
        first = cost_governor.guard(self.store, _request())
        self.assertEqual(first.decision, "allow")
        self.assertEqual(first.estimate_source, "listino")
        self.assertGreater(first.estimated_cost_usd, 0)
        second = cost_governor.guard(self.store, _request())
        self.assertEqual(second.month_spent_eur, first.estimated_cost_eur)
        cost_governor.release(first)
        cost_governor.release(second)
        third = cost_governor.guard(self.store, _request())
        self.assertEqual(third.month_spent_eur, 0)

    def test_a_zero_cap_denies_every_paid_call(self):
        self.store.set_setting("governor.monthly_cap_eur", 0)
        self.assertEqual(cost_governor.guard(self.store, _request()).decision, "deny")

    def test_a_free_local_model_passes_with_the_cap_used_up(self):
        self.store.set_setting("governor.monthly_cap_eur", 0)
        reservation = cost_governor.guard(self.store, _request(("ollama", "qwen3.5:9b")))
        self.assertEqual(reservation.decision, "allow")
        self.assertEqual(reservation.estimate_source, "gratuito")
        self.assertEqual(reservation.estimated_cost_usd, 0)

    def test_an_unknown_price_is_pessimistic_and_never_zero(self):
        reservation = cost_governor.guard(self.store, _request(UNKNOWN))
        self.assertEqual(reservation.estimate_source, "pessimistico")
        listed = cost_governor.guard(self.store, _request()).estimated_cost_usd
        self.assertGreater(reservation.estimated_cost_usd, listed)

    def test_an_unknown_price_is_denied_in_zero_budget(self):
        self.store.set_setting("modalita_costi", "zero_budget")
        reservation = cost_governor.guard(self.store, _request(UNKNOWN))
        self.assertEqual(reservation.decision, "deny")
        self.assertIn("sconosciuto", reservation.reason)

    def test_the_daily_rules_of_estimate_still_apply(self):
        self.store.set_setting("modalita_costi", "zero_budget")
        reservation = cost_governor.guard(self.store, _request())
        self.assertEqual(reservation.decision, "deny")
        self.assertIn("zero_budget", reservation.reason)

    def test_the_rate_converts_against_us(self):
        self.store.set_setting("governor.usd_per_eur", 2.0)
        reservation = cost_governor.guard(self.store, _request())
        self.assertGreaterEqual(reservation.estimated_cost_eur * 2, reservation.estimated_cost_usd)

    def test_empty_or_invalid_settings_fall_back_to_the_defaults(self):
        for value in ("", "abc", None):
            with self.subTest(value=value):
                self.store.set_setting("governor.monthly_cap_eur", value)
                self.store.set_setting("governor.usd_per_eur", value)
                self.assertEqual(cost_governor.monthly_cap_eur(self.store), 10.0)
                self.assertEqual(cost_governor.usd_per_eur(self.store), 1.0)
        for bad_rate in (0, -1):
            self.store.set_setting("governor.usd_per_eur", bad_rate)
            self.assertEqual(cost_governor.usd_per_eur(self.store), 1.0)
        self.store.set_setting("governor.monthly_cap_eur", -5)
        self.assertEqual(cost_governor.monthly_cap_eur(self.store), 0.0)


class TestSettle(GuardCase):
    def test_settle_writes_one_cost_row_and_the_month_grows(self):
        reservation = cost_governor.guard(self.store, _request())
        settlement = cost_governor.settle(reservation, {"tokensIn": 1000, "tokensOut": 1000})
        self.assertEqual(settlement.cost_source, "listino")
        self.assertEqual(settlement.reservation_id, reservation.id)
        self.assertAlmostEqual(float(settlement.actual_cost_usd), 0.03, places=6)
        rows = _cost_rows(self.store)
        self.assertEqual(len(rows), 1)
        self.assertIn(reservation.id, rows[0]["detail"])
        self.assertAlmostEqual(self.store.spent_month(), 0.03, places=6)
        self.assertTrue(self.store.ledger.verify()["ok"])

    def test_settle_without_a_reservation_is_rejected(self):
        issued = cost_governor.guard(self.store, _request())
        forged = type(issued).from_dict({**issued.to_dict(), "id": "mai-emessa"})
        with self.assertRaises(cost_governor.CostGateError):
            cost_governor.settle(forged, {"tokensIn": 1})
        self.assertEqual(_cost_rows(self.store), [])

    def test_settling_twice_is_rejected(self):
        reservation = cost_governor.guard(self.store, _request())
        cost_governor.settle(reservation, {"tokensIn": 1, "tokensOut": 1})
        with self.assertRaises(cost_governor.CostGateError):
            cost_governor.settle(reservation, {"tokensIn": 1, "tokensOut": 1})
        self.assertEqual(len(_cost_rows(self.store)), 1)

    def test_a_declared_cost_wins(self):
        reservation = cost_governor.guard(self.store, _request())
        settlement = cost_governor.settle(reservation, {"tokensIn": 1, "costUsd": 0.5})
        self.assertEqual(
            (settlement.cost_source, float(settlement.actual_cost_usd)), ("dichiarato", 0.5)
        )

    def test_an_empty_usage_on_a_paid_model_is_not_zero(self):
        for usage in ({}, None, {"tokensIn": None, "tokensOut": "", "costUsd": None}):
            with self.subTest(usage=usage):
                reservation = cost_governor.guard(self.store, _request())
                settlement = cost_governor.settle(reservation, usage)
                self.assertEqual(settlement.cost_source, "pessimistico")
                self.assertEqual(settlement.actual_cost_usd, reservation.estimated_cost_usd)

    def test_an_unknown_price_settles_at_the_highest_of_estimate_and_tokens(self):
        reservation = cost_governor.guard(self.store, _request(UNKNOWN))
        small = cost_governor.settle(reservation, {"tokensIn": 1, "tokensOut": 1})
        self.assertEqual(small.actual_cost_usd, reservation.estimated_cost_usd)
        reservation = cost_governor.guard(self.store, _request(UNKNOWN))
        big = cost_governor.settle(reservation, {"tokensIn": 100000, "tokensOut": 100000})
        self.assertGreater(big.actual_cost_usd, reservation.estimated_cost_usd)

    def test_a_free_model_settles_at_zero(self):
        reservation = cost_governor.guard(self.store, _request(("ollama", "qwen3.5:9b")))
        settlement = cost_governor.settle(reservation, {"tokensIn": 10, "tokensOut": 10})
        self.assertEqual((settlement.cost_source, settlement.actual_cost_usd), ("gratuito", 0))


class TestSpentReadsTheLedger(GuardCase):
    def test_spent_today_counts_every_role(self):
        self.store.add_message("t", "tool", "fim", "", cost_usd=0.25, cost_source="listino")
        self.store.add_message("t", "agent", "Dora", "", cost_usd=0.5, cost_source="listino")
        self.assertAlmostEqual(self.store.spent_today(), 0.75, places=6)
        self.assertAlmostEqual(self.store.spent_month(), 0.75, places=6)
        self.assertEqual(len(_cost_rows(self.store)), 2)

    def test_an_empty_store_has_spent_nothing(self):
        self.assertEqual(self.store.spent_today(), 0)
        self.assertEqual(self.store.spent_month(), 0)

    def test_last_month_does_not_count(self):
        self.store.add_message("t", "agent", "Dora", "", cost_usd=0.5, cost_source="listino")
        next_month = dt.datetime.now() + dt.timedelta(days=32)
        self.assertEqual(self.store.spent_month(next_month), 0)

    def test_a_cost_written_only_in_the_ledger_counts(self):
        cost_governor.record_unconfirmed(self.store.ledger, "wo-1", "operatore-1")
        self.assertGreater(self.store.spent_month(), 0)
        row = _cost_rows(self.store)[0]
        self.assertEqual(row["outcome"], "non confermato")


class TestUnconfirmedCounts(GuardCase):
    """Un esito non confermato accettato a mano finisce nella spesa del mese."""

    def _coordinator(self, ledger):
        from types import SimpleNamespace

        from ryzhuk_os.durable_execution import DurableExecutionCoordinator

        closed = SimpleNamespace(position=3)
        workflow = SimpleNamespace(acknowledge_unconfirmed_execution=lambda *_a, **_k: closed)
        bridge = SimpleNamespace(work_orders=SimpleNamespace(repository=None))
        return DurableExecutionCoordinator(workflow, bridge, ledger=ledger)

    def test_acknowledging_writes_a_pessimistic_cost(self):
        coordinator = self._coordinator(self.store.ledger)
        coordinator.acknowledge_unconfirmed("wo-7", 3, operator_id="op", reason="controllato")
        rows = _cost_rows(self.store)
        self.assertEqual([row["outcome"] for row in rows], ["non confermato"])
        self.assertIn("wo-7", rows[0]["detail"])
        self.assertGreater(self.store.spent_month(), 0)

    def test_without_a_ledger_nothing_breaks(self):
        coordinator = self._coordinator(None)
        coordinator.acknowledge_unconfirmed("wo-7", 3, operator_id="", reason="")
        self.assertEqual(_cost_rows(self.store), [])


class TestFxWarning(GuardCase):
    def test_a_rate_never_set_warns(self):
        self.assertIn("cambio", cost_governor.fx_warning(self.store))

    def test_a_fresh_rate_does_not_warn(self):
        self.store.set_setting("governor.usd_per_eur", 1.08)
        self.assertEqual(cost_governor.fx_warning(self.store), "")

    def test_a_rate_older_than_30_days_warns_and_reaches_the_reservation(self):
        self.store.set_setting("governor.usd_per_eur", 1.08)
        later = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=31)
        warning = cost_governor.fx_warning(self.store, now=later)
        self.assertIn("30 giorni", warning)
        reservation = cost_governor.guard(self.store, _request(when=later))
        self.assertEqual(reservation.fx_warning, warning)


class _NeverCalled:
    """Un modello finto che registra ogni chiamata: qui non deve riceverne."""

    def __init__(self):
        self.calls = 0

    def __call__(self, *args, **kwargs):
        self.calls += 1
        return {"tokensIn": 1, "tokensOut": 1}


class TestHubPassesThroughGuard(GuardCase):
    def setUp(self):
        super().setUp()
        from ryzhuk_os import cognitive_service, providers
        from ryzhuk_os.hub import Hub

        self.hub = Hub(self.store, lambda _event: None)
        self.agent = self.store.add_agent(
            name="Dora", kind="api", provider=LISTED[0], model=LISTED[1]
        )
        self.inbox: list = []
        original_enqueue = cognitive_service.SERVICE.enqueue
        cognitive_service.SERVICE.enqueue = self.inbox.append
        self.addCleanup(setattr, cognitive_service.SERVICE, "enqueue", original_enqueue)
        original_run = providers.run
        self.fake = _NeverCalled()
        providers.run = self.fake
        self.addCleanup(setattr, providers, "run", original_run)
        self.guarded: list = []
        original_guard = cost_governor.guard

        def counting_guard(store, request, **kwargs):
            reservation = original_guard(store, request, **kwargs)
            self.guarded.append(reservation)
            return reservation

        cost_governor.guard = counting_guard
        self.addCleanup(setattr, cost_governor, "guard", original_guard)

    def _override(self, decision: str, reason: str) -> None:
        from ryzhuk_os import behavior_profiles

        original = behavior_profiles.check_governor_override
        behavior_profiles.check_governor_override = lambda *_args: (decision, reason)
        self.addCleanup(setattr, behavior_profiles, "check_governor_override", original)
        self.hub._resolve_behavior = lambda agent, mission_thread="": ("profilo", {})

    def test_an_override_ask_stays_ask_through_guard(self):
        self._override("ask", "profilo comportamento: paid_api_policy=ask")
        reason = self.hub._governor_check(self.agent)
        self.assertIn("paid_api_policy=ask", reason)
        self.assertEqual(len(self.guarded), 1)
        self.assertEqual([item.kind for item in self.inbox], ["cost"])

    def test_a_cap_deny_wins_over_an_override_ask(self):
        self.store.set_setting("governor.monthly_cap_eur", 0)
        self._override("ask", "profilo comportamento: paid_api_policy=ask")
        reason = self.hub._governor_check(self.agent)
        self.assertIn("tetto del mese", reason)
        self.assertEqual(self.inbox, [])

    def test_allow_goes_through_and_leaves_nothing_in_the_inbox(self):
        self.assertEqual(self.hub._governor_check(self.agent), "")
        self.assertEqual(self.guarded[0].decision, "allow")
        self.assertEqual(self.inbox, [])

    def test_over_the_cap_the_model_is_never_called(self):
        self.store.set_setting("governor.monthly_cap_eur", 0)
        self.hub.say_to_agent(self.agent["id"], "ciao")
        thread = "agent:" + self.agent["id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if any(m["role"] == "error" for m in self.store.messages(thread)):
                break
            time.sleep(0.05)
        errors = [m for m in self.store.messages(thread) if m["role"] == "error"]
        self.assertTrue(errors)
        self.assertIn("tetto del mese", errors[0]["text"])
        self.assertEqual(self.fake.calls, 0)


# ------------------------------------- S01, revisione: le correzioni chieste


def _open_ids(store) -> set:
    with cost_governor._OPEN_LOCK:
        return {key for key, entry in cost_governor._OPEN.items() if entry[0] is store}


class _Answers:
    """Un modello finto che risponde «fatto» oppure fallisce con una chiave sbagliata."""

    def __init__(self, usage=None, error: bool = False):
        self.usage = usage if usage is not None else {"tokensIn": 1000, "tokensOut": 1000}
        self.error = error

    def __call__(self, agent, secret, system, messages, on_chunk, *args, **kwargs):
        if self.error:
            from ryzhuk_os.providers import ProviderError

            raise ProviderError("chiave non valida")
        on_chunk("fatto")
        return dict(self.usage)


class HubCase(GuardCase):
    def setUp(self):
        super().setUp()
        from ryzhuk_os import providers
        from ryzhuk_os.hub import Hub

        self.hub = Hub(self.store, lambda _event: None)
        original_run = providers.run
        self.addCleanup(setattr, providers, "run", original_run)

    def _answer(self, provider_model, fake, **agent_fields) -> dict:
        from ryzhuk_os import providers

        providers.run = fake
        agent = self.store.add_agent(
            name="Dora",
            kind="api",
            provider=provider_model[0],
            model=provider_model[1],
            **agent_fields,
        )
        thread = "agent:" + agent["id"]
        self.store.add_message(thread, "user", "Operatore", "ciao")
        self.hub._start(thread, agent, self.hub._private_turn, wait=True)
        return agent


class TestUnknownPriceCountsWithoutSettle(HubCase):
    """Punto 1: un modello fuori listino, nessun settle, il tetto lo conta comunque."""

    def test_add_message_writes_the_pessimistic_figure_never_zero(self):
        self.store.add_message(
            "t",
            "agent",
            "Dora",
            "ok",
            cost_usd=0.0,
            cost_source="sconosciuto",
            provider=UNKNOWN[0],
            model=UNKNOWN[1],
            tokens_in=10,
            tokens_out=10,
        )
        self.assertGreater(self.store.spent_month(), 0)
        self.assertEqual(
            self.store.spent_month(),
            cost_governor.pessimistic_cost_usd({"tokensIn": 10, "tokensOut": 10}),
        )
        self.assertIn('"src":"pessimistico"', _cost_rows(self.store)[0]["detail"])

    def test_a_free_model_without_a_price_stays_at_zero(self):
        self.store.add_message(
            "t",
            "agent",
            "Olga",
            "ok",
            cost_source="sconosciuto",
            provider="ollama",
            model="qwen3.5:9b",
        )
        self.assertEqual(self.store.spent_month(), 0)

    def test_an_unknown_model_through_the_hub_counts_after_the_reservation_closes(self):
        self._answer(UNKNOWN, _Answers())
        self.assertEqual(_open_ids(self.store), set())
        spent = self.store.spent_month()
        self.assertGreater(spent, 0)
        self.store.set_setting("governor.monthly_cap_eur", spent)
        self.assertEqual(cost_governor.guard(self.store, _request()).decision, "deny")


class TestNoDoubleCount(HubCase):
    """Punto 3: il costo vero scritto chiude la riserva; le voci scadute si tolgono."""

    def test_after_a_reply_the_month_counts_the_real_cost_once(self):
        self._answer(LISTED, _Answers({"tokensIn": 1000, "tokensOut": 1000}))
        self.assertEqual(_open_ids(self.store), set())
        self.assertAlmostEqual(self.store.spent_month(), 0.03, places=6)
        after = cost_governor.guard(self.store, _request())
        self.assertAlmostEqual(float(after.month_spent_eur), 0.03, places=6)

    def test_a_failed_call_closes_its_reservation(self):
        self._answer(LISTED, _Answers(error=True))
        self.assertEqual(_open_ids(self.store), set())

    def test_expired_entries_are_removed(self):
        reservation = cost_governor.guard(self.store, _request())
        with cost_governor._OPEN_LOCK:
            entry = cost_governor._OPEN[reservation.id]
            stale = time.time() - cost_governor.RESERVATION_TTL_S - 1
            cost_governor._OPEN[reservation.id] = entry[:3] + (stale,)
        self.assertEqual(cost_governor._open_usd(self.store, time.time()), 0)
        self.assertNotIn(reservation.id, _open_ids(self.store))


class TestLongJobsKeepTheirReservation(GuardCase):
    """Punto 4: una riserva pesa sul tetto finche' si puo' ancora chiudere."""

    def test_a_reservation_older_than_15_minutes_still_counts_and_settles(self):
        reservation = cost_governor.guard(self.store, _request())
        with cost_governor._OPEN_LOCK:
            entry = cost_governor._OPEN[reservation.id]
            cost_governor._OPEN[reservation.id] = entry[:3] + (time.time() - 3600,)
        self.assertEqual(
            cost_governor._open_usd(self.store, time.time()),
            float(reservation.estimated_cost_usd),
        )
        cost_governor.settle(reservation, {"tokensIn": 1, "tokensOut": 1})

    def test_the_reservation_lasts_as_long_as_the_settle_window(self):
        self.assertEqual(cost_governor.RESERVATION_TTL_S, 24 * 3600)


class TestGuardIsAtomic(GuardCase):
    """Punto 2: due chiamate vicine al tetto, in parallelo: ne passa una sola."""

    def test_two_threads_near_the_cap_only_one_passes(self):
        import threading

        cost = float(cost_governor.guard(self.store, _request()).estimated_cost_usd)
        cost_governor.forget_reservations(self.store)
        self.store.set_setting("governor.monthly_cap_eur", cost * 1.5)
        barrier = threading.Barrier(2)
        original = self.store.spent_month

        def slow_spent_month(*args, **kwargs):
            try:
                barrier.wait(timeout=0.5)  # senza lucchetto le due letture si incrociano
            except threading.BrokenBarrierError:
                pass
            return original(*args, **kwargs)

        self.store.spent_month = slow_spent_month
        decisions: list = []
        workers = [
            threading.Thread(
                target=lambda: decisions.append(
                    cost_governor.guard(self.store, _request()).decision
                )
            )
            for _ in range(2)
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=10)
        self.assertEqual(sorted(decisions), ["allow", "deny"])


class TestTransitionMonth(GuardCase):
    """Punto 5: registro piu' messaggi scritti prima della prima voce di costo."""

    def test_old_messages_and_ledger_only_costs_add_up(self):
        self.store.add_message("t", "agent", "Dora", "vecchio", cost_usd=0.5)
        time.sleep(0.01)  # la voce del registro viene dopo il messaggio vecchio
        cost_governor.record_unconfirmed(self.store.ledger, "wo-1", "op")
        self.store.add_message("t", "agent", "Dora", "", cost_usd=0.25, cost_source="listino")
        expected = 0.5 + cost_governor.pessimistic_cost_usd({}) + 0.25
        self.assertAlmostEqual(self.store.spent_month(), expected, places=6)

    def test_without_ledger_costs_every_message_counts(self):
        self.store.add_message("t", "agent", "Dora", "vecchio", cost_usd=0.5)
        self.assertAlmostEqual(self.store.spent_month(), 0.5, places=6)


class TestUnknownMessageCarriesItsFigure(HubCase):
    """Ri-revisione B: il tetto della missione e quello del mese contano la stessa cifra."""

    def test_the_message_keeps_the_pessimistic_figure_it_wrote(self):
        self.store.add_message(
            "t",
            "agent",
            "Dora",
            "ok",
            cost_source="sconosciuto",
            provider=UNKNOWN[0],
            model=UNKNOWN[1],
            tokens_in=10,
            tokens_out=10,
        )
        expected = cost_governor.pessimistic_cost_usd({"tokensIn": 10, "tokensOut": 10})
        message = self.store.messages("t")[-1]
        self.assertEqual(message["costUsd"], expected)
        self.assertEqual(message["costSource"], "sconosciuto")
        self.assertEqual(self.store.spent_on("t"), expected)
        self.assertEqual(self.store.spent_month(), expected)

    def test_old_messages_still_count_once(self):
        self.store.add_message("t", "agent", "Dora", "vecchio", cost_usd=0.5)
        self.store.add_message(
            "t", "agent", "Dora", "ok", cost_source="sconosciuto", provider=UNKNOWN[0], model="x"
        )
        expected = 0.5 + cost_governor.pessimistic_cost_usd({})
        self.assertAlmostEqual(self.store.spent_month(), expected, places=6)
        self.assertAlmostEqual(self.store.spent_on("t"), expected, places=6)

    def test_the_count_does_not_depend_on_the_clock(self):
        """Il registro arrotonda al millesimo: prima, uguale o dopo, conta una volta sola."""
        self.store.add_message(
            "t", "agent", "Dora", "ok", cost_source="sconosciuto", provider=UNKNOWN[0], model="x"
        )
        first = self.store.ledger.first_cost_at()
        priced = cost_governor.pessimistic_cost_usd({})
        for offset in (-0.0004, 0.0, 0.0004):
            with self.subTest(offset=offset):
                store = self.store
                message = store.add_message(
                    "t", "agent", "Dora", "vecchio", cost_usd=0.25, created_at=first + offset
                )
                self.assertAlmostEqual(store.spent_month(), priced + 0.25, places=6)
                store._db.execute("DELETE FROM messages WHERE id = ?", (message["id"],))
                store._db.commit()


class TestLocalCustomIsFree(HubCase):
    """Ri-revisione A: un servizio `custom` all'indirizzo locale non consuma il tetto."""

    def test_local_addresses(self):
        for url in (
            "http://localhost:1234/v1",
            "http://127.0.0.5:1234/v1",
            "http://[::1]:8080",
            "http://192.168.1.10:1234/v1",
            "http://10.0.0.2/v1",
            "http://172.16.3.4",
        ):
            with self.subTest(url=url):
                self.assertTrue(cost_governor.is_free("custom", "qualunque", url))

    def test_remote_empty_or_broken_addresses_are_not_free(self):
        for url in ("https://api.esempio.it/v1", "", None, "http://[rotto", "localhost"):
            with self.subTest(url=url):
                self.assertFalse(cost_governor.is_free("custom", "qualunque", url))

    def test_only_custom_is_trusted_by_address(self):
        self.assertFalse(cost_governor.is_free("openai", "gpt-mai-visto", "http://127.0.0.1"))

    def test_guard_reserves_nothing_for_a_local_custom(self):
        self.store.set_setting("governor.monthly_cap_eur", 0.000001)
        reservation = cost_governor.guard(
            self.store,
            cost_governor.GovernorRequest(
                provider="custom", model="m", base_url="http://127.0.0.1:1234/v1"
            ),
        )
        self.assertEqual(reservation.decision, "allow")
        self.assertEqual(reservation.estimated_cost_usd, 0)

    def test_a_local_custom_through_the_hub_does_not_spend(self):
        self._answer(("custom", "qwen-locale"), _Answers(), baseUrl="http://localhost:1234/v1")
        self.assertEqual(self.store.spent_month(), 0)

    def test_a_remote_unknown_custom_through_the_hub_spends(self):
        self._answer(("custom", "ignoto"), _Answers(), baseUrl="https://api.esempio.it/v1")
        self.assertGreater(self.store.spent_month(), 0)


class TestPessimisticRatesCoverEveryList(unittest.TestCase):
    """Il massimo guarda listino nel codice e calendario, non gli estremi del catalogo scaricato."""

    def test_the_downloaded_catalogue_does_not_raise_the_maximum(self):
        before = cost_governor._pessimistic_rates()
        with pricing.LOCK:
            saved = dict(pricing.DOWNLOADED)
            pricing.DOWNLOADED.clear()
            pricing.DOWNLOADED.update(
                {
                    "caro/modello": {"in": 900.0, "out": 2000.0},
                    "openrouter/auto": {"in": -1000000.0, "out": -1000000.0},
                }
            )

        def restore():
            with pricing.LOCK:
                pricing.DOWNLOADED.clear()
                pricing.DOWNLOADED.update(saved)

        self.addCleanup(restore)
        self.assertEqual(cost_governor._pessimistic_rates(), before)

    def test_the_calendar_raises_the_maximum(self):
        original = pricing.load_calendar
        pricing.load_calendar = lambda: {
            "rows": [{"provider": "x", "model": "y", "in": 700, "out": 800}, {"in": "rotto"}]
        }
        self.addCleanup(setattr, pricing, "load_calendar", original)
        self.assertEqual(cost_governor._pessimistic_rates(), {"in": 700.0, "out": 800.0})


# ------------------------------------------- S02: i buchi del tetto chiusi


def _cost_details(store: Store) -> list[dict]:
    import json

    return [json.loads(row["detail"]) for row in _cost_rows(store)]


class TestMetered(GuardCase):
    """La porta per le chiamate fuori dall'hub: guard prima, settle dopo, mai release."""

    def test_an_allowed_call_settles_its_usage(self):
        with cost_governor.Metered(self.store, _request(), purpose="prova") as meter:
            meter.usage = {"tokensIn": 1000, "tokensOut": 1000}
        self.assertAlmostEqual(meter.cost_usd, 0.03, places=6)
        self.assertAlmostEqual(self.store.spent_month(), 0.03, places=6)
        self.assertEqual(_open_ids(self.store), set())

    def test_a_denied_call_never_runs(self):
        self.store.set_setting("governor.monthly_cap_eur", 0)
        ran = []
        with self.assertRaises(cost_governor.CostDenied) as caught:
            with cost_governor.Metered(self.store, _request()):
                ran.append(1)
        self.assertEqual(ran, [])
        self.assertIn("tetto del mese", str(caught.exception))
        self.assertEqual(_cost_rows(self.store), [])

    def test_an_ask_goes_to_the_owner_inbox_and_never_runs(self):
        from ryzhuk_os import cognitive_service

        inbox: list = []
        original = cognitive_service.SERVICE.enqueue
        cognitive_service.SERVICE.enqueue = inbox.append
        self.addCleanup(setattr, cognitive_service.SERVICE, "enqueue", original)
        self.store.set_setting("modalita_costi", "budget_protetto")
        self.store.set_setting("soglia_conferma_costo", 0.0000001)
        ran = []
        with self.assertRaises(cost_governor.CostDenied):
            with cost_governor.Metered(self.store, _request(), purpose="playground"):
                ran.append(1)
        self.assertEqual(ran, [])
        self.assertEqual(len(inbox), 1)
        self.assertEqual(inbox[0].kind, "cost")
        self.assertEqual(inbox[0].resource_ref, "costo:playground")
        self.assertIn("playground", inbox[0].detail)
        self.assertEqual(_cost_rows(self.store), [])

    def test_a_deny_does_not_fill_the_inbox(self):
        from ryzhuk_os import cognitive_service

        inbox: list = []
        original = cognitive_service.SERVICE.enqueue
        cognitive_service.SERVICE.enqueue = inbox.append
        self.addCleanup(setattr, cognitive_service.SERVICE, "enqueue", original)
        self.store.set_setting("governor.monthly_cap_eur", 0)
        with self.assertRaises(cost_governor.CostDenied):
            with cost_governor.Metered(self.store, _request(), agent={"id": "a1", "name": "Dora"}):
                pass
        self.assertEqual(inbox, [])

    def test_a_failed_call_pays_the_estimate(self):
        with self.assertRaises(RuntimeError):
            with cost_governor.Metered(self.store, _request()):
                raise RuntimeError("caduta")
        self.assertGreater(self.store.spent_month(), 0)
        self.assertEqual(_open_ids(self.store), set())

    def test_no_request_means_nothing_to_govern(self):
        with cost_governor.Metered(self.store, None) as meter:
            meter.usage = {"tokensIn": 5}
        self.assertEqual(meter.cost_usd, 0.0)
        self.assertEqual(_cost_rows(self.store), [])

    def test_request_for_needs_provider_and_model(self):
        self.assertIsNone(cost_governor.request_for({}))
        self.assertIsNone(cost_governor.request_for(None))
        self.assertIsNone(cost_governor.request_for({"provider": "anthropic", "model": " "}))
        request = cost_governor.request_for(
            {"provider": "custom", "model": "m", "baseUrl": "http://127.0.0.1:1234"}
        )
        self.assertEqual(request.base_url, "http://127.0.0.1:1234")


class TestBudgetRequest(GuardCase):
    """Un motore esterno chiede un budget, non dei token."""

    def test_a_budget_is_reserved_whole(self):
        reservation = cost_governor.guard(self.store, _request(budget_usd=0.5))
        self.assertEqual(reservation.decision, "allow")
        self.assertEqual(reservation.estimate_source, "pessimistico")
        self.assertAlmostEqual(float(reservation.estimated_cost_usd), 0.5, places=6)

    def test_a_zero_budget_is_free(self):
        reservation = cost_governor.guard(self.store, _request(budget_usd=0))
        self.assertEqual(reservation.estimate_source, "gratuito")

    def test_a_budget_over_the_cap_is_denied(self):
        self.store.set_setting("governor.monthly_cap_eur", 1)
        self.assertEqual(
            cost_governor.guard(self.store, _request(budget_usd=float("inf"))).decision, "deny"
        )


class TestSettleEntryId(GuardCase):
    def test_the_entry_takes_the_given_id_and_add_message_does_not_repeat_it(self):
        reservation = cost_governor.guard(self.store, _request())
        cost_governor.settle(reservation, {"tokensIn": 1000, "tokensOut": 1000}, entry_id="msg1")
        self.store.add_message(
            "t", "agent", "Dora", "ok", cost_usd=0.03, cost_source="listino", message_id="msg1"
        )
        self.assertEqual([detail["id"] for detail in _cost_details(self.store)], ["msg1"])
        self.assertAlmostEqual(self.store.spent_month(), 0.03, places=6)
        self.assertAlmostEqual(self.store.spent_on("t"), 0.03, places=6)

    def test_an_empty_id_gets_a_fresh_one(self):
        reservation = cost_governor.guard(self.store, _request())
        done = cost_governor.settle(reservation, {}, entry_id="  ")
        self.assertTrue(done.ledger_entry_id.startswith("costo-"))


class TestSettleKeepsTheRowMetadata(GuardCase):
    """La voce scritta da settle ha gli stessi campi di quella di add_message (S02)."""

    DETAILS = {
        "role": "agent",
        "task_id": "missione-1",
        "behavior_profile": "prudente",
        "behavior_audit": '{"profile":"prudente"}',
        "price_window": "picco",
        "escalated": True,
        "reason": "riserva: Bea",
    }

    def _row(self) -> dict:
        rows = self.store._rows("SELECT * FROM cost_ledger")
        self.assertEqual(len(rows), 1)
        return rows[0]

    def test_every_detail_reaches_the_row(self):
        reservation = cost_governor.guard(self.store, _request())
        cost_governor.settle(
            reservation, {"tokensIn": 1000, "tokensOut": 1000}, details=self.DETAILS
        )
        row = self._row()
        for key, value in self.DETAILS.items():
            expected = 1 if value is True else value
            self.assertEqual(row[key], expected, key)
        self.assertEqual(row["currency"], "USD")
        self.assertEqual(row["result_quality"], "unknown")

    def test_no_details_leave_the_old_defaults(self):
        reservation = cost_governor.guard(self.store, _request())
        cost_governor.settle(reservation, {}, details=None)
        row = self._row()
        for key in ("task_id", "behavior_profile", "behavior_audit", "price_window", "reason"):
            self.assertEqual(row[key], "", key)
        self.assertEqual(row["escalated"], 0)

    def test_empty_or_wrong_details_break_nothing(self):
        reservation = cost_governor.guard(self.store, _request())
        cost_governor.settle(
            reservation, {}, details={"task_id": None, "escalated": "", "ignoto": 1}
        )
        row = self._row()
        self.assertEqual(row["task_id"], "")
        self.assertEqual(row["escalated"], 0)

    def test_the_preview_is_the_settled_figure(self):
        reservation = cost_governor.guard(self.store, _request())
        usage = {"tokensIn": 1000, "tokensOut": 1000}
        preview = cost_governor.preview_cost(reservation, usage)
        done = cost_governor.settle(reservation, usage)
        self.assertEqual(preview, float(done.actual_cost_usd))


class _Flaky:
    """Un modello finto: i primi `failures` tentativi cadono, poi risponde."""

    def __init__(self, failures: int, retryable: bool = True, usage=None):
        self.failures = failures
        self.retryable = retryable
        self.usage = usage or {"tokensIn": 1000, "tokensOut": 1000}
        self.seen: list = []

    def __call__(self, agent, secret, system, messages, on_chunk, *args, **kwargs):
        from ryzhuk_os.providers import ProviderError

        self.seen.append(agent["name"])
        if len(self.seen) <= self.failures:
            raise ProviderError("servizio occupato", retryable=self.retryable)
        on_chunk("fatto")
        return dict(self.usage)


class TestHubEveryCallPassesTheGate(HubCase):
    """Ritentativi e riserva passano di nuovo da guard; un solo costo per risposta."""

    def setUp(self):
        super().setUp()
        from ryzhuk_os import cognitive_service, hub

        self.guarded: list = []
        original_guard = cost_governor.guard

        def counting_guard(store, request, **kwargs):
            reservation = original_guard(store, request, **kwargs)
            self.guarded.append(reservation)
            return reservation

        cost_governor.guard = counting_guard
        self.addCleanup(setattr, cost_governor, "guard", original_guard)
        self.inbox: list = []
        original_enqueue = cognitive_service.SERVICE.enqueue
        cognitive_service.SERVICE.enqueue = self.inbox.append
        self.addCleanup(setattr, cognitive_service.SERVICE, "enqueue", original_enqueue)
        original_sleep = hub.time.sleep
        hub.time.sleep = lambda _s: None
        self.addCleanup(setattr, hub.time, "sleep", original_sleep)

    def _reply(self, agent: dict) -> dict:
        return self.store.messages("agent:" + agent["id"])[-1]

    def test_each_retry_asks_the_gate_again(self):
        agent = self._answer(LISTED, _Flaky(2))
        self.assertEqual(len(self.guarded), 3)
        reply = self._reply(agent)
        self.assertEqual(reply["role"], "agent")
        # la risposta e due tentativi caduti, pagati alla stima: tre voci, il
        # messaggio porta la somma e la voce col suo id e' quella che ha risposto
        details = _cost_details(self.store)
        self.assertEqual(len(details), 3)
        mine = [detail for detail in details if detail["id"] == reply["id"]]
        self.assertEqual(mine[0]["src"], "listino")
        self.assertAlmostEqual(reply["costUsd"], self.store.spent_month(), places=6)
        self.assertEqual(_open_ids(self.store), set())

    def test_a_retry_over_the_cap_stops_the_job(self):
        self.store.set_setting("governor.monthly_cap_eur", 0.02)  # basta per un tentativo
        fake = _Flaky(5)
        agent = self._answer(LISTED, fake)
        self.assertEqual(len(fake.seen), 1)
        reply = self._reply(agent)
        self.assertEqual(reply["role"], "error")
        self.assertIn("tetto del mese", reply["text"])

    def test_the_backup_asks_the_gate_again(self):
        backup = self.store.add_agent(
            name="Riserva", kind="api", provider="anthropic", model="claude-sonnet-5"
        )
        fake = _Flaky(1, retryable=False)
        agent = self._answer(LISTED, fake, params={"riserva": backup["id"]})
        self.assertEqual(fake.seen, ["Dora", "Riserva"])
        self.assertEqual(
            [(r.provider, r.model) for r in self.guarded],
            [LISTED, ("anthropic", "claude-sonnet-5")],
        )
        self.assertEqual(self._reply(agent)["role"], "agent")

    def test_the_hub_row_keeps_the_fields_add_message_wrote(self):
        from ryzhuk_os import hub as hub_module

        backup = self.store.add_agent(
            name="Riserva", kind="api", provider="anthropic", model="claude-sonnet-5"
        )
        agent = self._answer(LISTED, _Flaky(1, retryable=False), params={"riserva": backup["id"]})
        reply = self._reply(agent)
        row = self.store._rows("SELECT * FROM cost_ledger WHERE id = ?", (reply["id"],))[0]
        self.assertEqual(row["role"], "agent")
        self.assertEqual(row["escalated"], 1)
        self.assertEqual(row["reason"], "riserva: Riserva")
        self.assertEqual(
            row["price_window"],
            hub_module.pricing.calendar_window_for(
                "anthropic", "claude-sonnet-5", hub_module._utcnow()
            ),
        )
        # La chiamata caduta prima della riserva ha la sua voce, con gli stessi campi.
        second = self.store._rows("SELECT * FROM cost_ledger WHERE id = ?", (reply["id"] + "-2",))
        self.assertEqual([r["role"] for r in second], ["agent"])

    def test_a_failed_job_row_is_an_error_row(self):
        agent = self._answer(LISTED, _Flaky(1, retryable=False))
        reply = self._reply(agent)
        self.assertEqual(reply["role"], "error")
        rows = self.store._rows("SELECT role FROM cost_ledger WHERE id = ?", (reply["id"],))
        self.assertEqual([r["role"] for r in rows], ["error"])

    def test_a_free_agent_with_a_paid_backup_asks(self):
        backup = self.store.add_agent(
            name="Riserva", kind="api", provider="anthropic", model="claude-sonnet-5"
        )
        fake = _Flaky(1, retryable=False)
        agent = self._answer(("ollama", "qwen3.5:9b"), fake, params={"riserva": backup["id"]})
        self.assertEqual(fake.seen, ["Dora"])  # la riserva a pagamento non parte
        reply = self._reply(agent)
        self.assertEqual(reply["role"], "error")
        self.assertIn("serve il tuo ok", reply["text"])
        self.assertEqual([item.kind for item in self.inbox], ["cost"])
        self.assertEqual(self.store.spent_month(), 0)

    def test_a_free_agent_with_a_free_backup_just_switches(self):
        backup = self.store.add_agent(
            name="Riserva", kind="api", provider="ollama", model="llama3.2"
        )
        fake = _Flaky(1, retryable=False)
        agent = self._answer(("ollama", "qwen3.5:9b"), fake, params={"riserva": backup["id"]})
        self.assertEqual(fake.seen, ["Dora", "Riserva"])
        self.assertEqual(self._reply(agent)["role"], "agent")
        self.assertEqual(self.inbox, [])

    def test_one_reply_one_cost_entry(self):
        agent = self._answer(LISTED, _Answers({"tokensIn": 1000, "tokensOut": 1000}))
        reply = self._reply(agent)
        self.assertEqual([d["id"] for d in _cost_details(self.store)], [reply["id"]])
        self.assertAlmostEqual(self.store.spent_month(), 0.03, places=6)

    def test_a_failed_job_keeps_its_cost(self):
        agent = self._answer(LISTED, _Answers(error=True))
        reply = self._reply(agent)
        self.assertEqual(reply["role"], "error")
        self.assertGreater(self.store.spent_month(), 0)
        self.assertAlmostEqual(reply["costUsd"], self.store.spent_month(), places=6)
        self.assertEqual([d["src"] for d in _cost_details(self.store)], ["pessimistico"])
        self.assertEqual(_open_ids(self.store), set())


class TestLocalCustomProxyLimit(GuardCase):
    """Limite dichiarato (S02): un `custom` locale conta zero anche se fa da proxy.

    Da qui non si vede cosa c'e' dietro l'indirizzo locale. Se questo test
    cambia, va cambiata anche la nota in `cost_governor.is_free`.
    """

    def test_a_local_custom_service_counts_zero(self):
        request = _request(("custom", "gpt-a-pagamento"), base_url="http://127.0.0.1:4000")
        reservation = cost_governor.guard(self.store, request)
        self.assertEqual(reservation.estimate_source, "gratuito")
        cost_governor.settle(reservation, {"tokensIn": 100000, "tokensOut": 100000})
        self.assertEqual(self.store.spent_month(), 0)

    def test_a_remote_custom_service_is_paid(self):
        request = _request(("custom", "gpt-a-pagamento"), base_url="https://proxy.example.com")
        reservation = cost_governor.guard(self.store, request)
        self.assertEqual(reservation.estimate_source, "pessimistico")


class _Http:
    """`httpx.post` finto: risponde col corpo dato e conta le chiamate."""

    def __init__(self, body: dict):
        self.body = body
        self.urls: list[str] = []

    def __call__(self, url, **kwargs):
        self.urls.append(url)
        return mock.Mock(raise_for_status=lambda: None, json=lambda: self.body)


class TestCallsOutsideTheHubCountInTheMonth(GuardCase):
    """S02, criterio 4b: riassunto della missione, FIM ed embedding entrano nel mese.

    Il playground e' provato col server vero in `tests/test_ryzhuk_os.py`
    (`TestPromptVersioningHttp`).
    """

    def test_the_mission_summary_spends(self):
        from types import SimpleNamespace

        from ryzhuk_os import mission, providers

        def fake_run(agent, secret, system, messages, on_chunk, *args, **kwargs):
            on_chunk("riassunto")
            return {"tokensIn": 1000, "tokensOut": 1000}

        boss = {"provider": LISTED[0], "model": LISTED[1], "credentialId": ""}
        owner = SimpleNamespace(store=self.store, boss=boss)
        with mock.patch.object(providers, "run", fake_run):
            text = mission.Mission._summarize_log(owner, "mosse passate")
        self.assertEqual(text, "riassunto")
        self.assertAlmostEqual(self.store.spent_month(), 0.03, places=6)
        self.assertEqual(_open_ids(self.store), set())

    def test_a_denied_mission_summary_is_empty_and_never_runs(self):
        from types import SimpleNamespace

        from ryzhuk_os import mission, providers

        self.store.set_setting("governor.monthly_cap_eur", 0)
        boss = {"provider": LISTED[0], "model": LISTED[1], "credentialId": ""}
        owner = SimpleNamespace(store=self.store, boss=boss)
        never = _NeverCalled()
        with mock.patch.object(providers, "run", never):
            self.assertEqual(mission.Mission._summarize_log(owner, "mosse"), "")
        self.assertEqual(never.calls, 0)

    def _fim(self, model: str, body: dict) -> tuple[list, _Http]:
        from ryzhuk_os import completion

        http = _Http(body)
        credential = {"provider": "deepseek", "model": model}
        with mock.patch("httpx.post", http):
            out = completion.fim_suggestions(credential, "chiave", "def f(", ")", store=self.store)
        return out, http

    def test_fim_on_a_listed_model_spends(self):
        usage = {"prompt_tokens": 300, "completion_tokens": 20}
        body = {"choices": [{"text": "x"}], "usage": usage}
        out, http = self._fim("deepseek-flash", body)
        self.assertEqual(out, "x")
        self.assertEqual(len(http.urls), 1)
        expected = pricing.cost({"tokensIn": 300, "tokensOut": 20}, "deepseek", "deepseek-flash")
        self.assertGreater(self.store.spent_month(), 0)
        self.assertAlmostEqual(self.store.spent_month(), expected[0], places=6)
        self.assertEqual(_open_ids(self.store), set())

    def test_fim_with_an_unknown_price_starts_and_counts_the_estimate(self):
        """Il modello di default (`deepseek-chat`) non e' in listino: parte e conta
        la stima pessimistica di S01 (mai zero)."""
        usage = {"prompt_tokens": 300, "completion_tokens": 20}
        out, http = self._fim("deepseek-chat", {"choices": [{"text": "x"}], "usage": usage})
        self.assertEqual(out, "x")
        self.assertEqual(len(http.urls), 1)
        pessimistic = cost_governor.pessimistic_cost_usd({"tokensIn": 300, "tokensOut": 20})
        self.assertGreaterEqual(self.store.spent_month(), pessimistic)
        self.assertEqual([d["src"] for d in _cost_details(self.store)], ["pessimistico"])
        self.assertEqual(_open_ids(self.store), set())

    def test_fim_uses_the_default_model_when_the_key_has_none(self):
        from ryzhuk_os import completion

        request = completion.fim_request({"provider": "deepseek"}, "def f(")
        self.assertEqual(request.model, completion.FIM_MODEL)
        self.assertEqual(completion.fim_request({}, "").estimated_tokens_in, 1)

    def test_fim_over_the_cap_falls_back_to_the_trigram(self):
        from ryzhuk_os import completion

        self.store.set_setting("governor.monthly_cap_eur", 0)
        pair = ({"provider": "deepseek", "model": "deepseek-flash"}, "chiave")
        http = _Http({"choices": [{"text": "x"}]})
        with (
            mock.patch.object(completion, "_fim_credential", return_value=pair),
            mock.patch("httpx.post", http),
        ):
            out = completion.complete(self.store, Path(tempfile.mkdtemp()), "a b a b a", 9)
        self.assertEqual(http.urls, [])
        self.assertNotEqual(out, ["x"])

    def _embed(self, model: str, base: str, body: dict):
        from ryzhuk_os import embeddings

        http = _Http(body)
        fn = embeddings.openai_embedder("chiave", model, base, store=self.store)
        with mock.patch.object(embeddings.httpx, "post", http):
            return fn("testo da indicizzare"), http

    def test_an_embedding_on_a_listed_model_spends(self):
        row = {"provider": "openai", "model": "emb-a-listino", "in": 2.0, "out": 0.0}
        original = pricing.load_calendar
        pricing.load_calendar = lambda: {"rows": [row]}
        self.addCleanup(setattr, pricing, "load_calendar", original)
        body = {"data": [{"embedding": [0.1]}], "usage": {"prompt_tokens": 1000}}
        vector, http = self._embed("emb-a-listino", "https://api.openai.com/v1", body)
        self.assertEqual(vector, [0.1])
        self.assertAlmostEqual(self.store.spent_month(), 0.002, places=6)
        self.assertEqual(_open_ids(self.store), set())

    def test_an_embedding_with_an_unknown_price_starts_and_counts_the_estimate(self):
        body = {"data": [{"embedding": [0.2]}], "usage": {"prompt_tokens": 1000}}
        vector, http = self._embed("text-embedding-3-small", "https://api.openai.com/v1", body)
        self.assertEqual(vector, [0.2])
        self.assertEqual(len(http.urls), 1)
        self.assertGreaterEqual(
            self.store.spent_month(), cost_governor.pessimistic_cost_usd({"tokensIn": 1000})
        )
        self.assertEqual([d["src"] for d in _cost_details(self.store)], ["pessimistico"])

    def test_an_embedding_over_the_cap_never_starts(self):
        from ryzhuk_os import embeddings

        self.store.set_setting("governor.monthly_cap_eur", 0)
        with self.assertRaises(cost_governor.CostDenied):
            self._embed("text-embedding-3-small", "https://api.openai.com/v1", {})
        self.assertEqual(_cost_rows(self.store), [])
        self.assertEqual(embeddings.embedding_request("m", "", "").estimated_tokens_in, 1)

    def test_a_local_embedding_service_is_free(self):
        body = {"data": [{"embedding": [0.3]}], "usage": {"prompt_tokens": 1000}}
        vector, http = self._embed("qualunque", "http://127.0.0.1:8000/v1", body)
        self.assertEqual(vector, [0.3])
        self.assertEqual(self.store.spent_month(), 0)


if __name__ == "__main__":
    unittest.main()
