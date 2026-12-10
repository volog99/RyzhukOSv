"""T-007 (RFC-004): lavori AI programmati nelle fasce economiche."""

from __future__ import annotations

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os import cognitive_service, pricing
from ryzhuk_os import schedule as schedules
from ryzhuk_os.store import Store

WEEKDAY_PEAK = dt.datetime(2026, 9, 28, 2, 0, tzinfo=dt.timezone.utc)  # lunedi, in picco
WEEKDAY_OFF_PEAK = dt.datetime(2026, 9, 28, 12, 0, tzinfo=dt.timezone.utc)  # lunedi, fuori picco
SATURDAY = dt.datetime(2026, 10, 3, 2, 0, tzinfo=dt.timezone.utc)
SUNDAY = dt.datetime(2026, 10, 4, 2, 0, tzinfo=dt.timezone.utc)

_ORIGINAL_CALENDAR_PATH = pricing.CALENDAR_PATH


def setUpModule():
    # Isola questi test dal vero `data/pricing/calendar.json` (T-006): senza
    # calendario, `pricing.py` torna alla riserva `TABLE` (DeepSeek picco
    # lun-ven 01-04 e 06-10 UTC, meta' prezzo fuori picco).
    pricing.CALENDAR_PATH = Path(tempfile.mkdtemp()) / "calendar.json"


def tearDownModule():
    pricing.CALENDAR_PATH = _ORIGINAL_CALENDAR_PATH


def _store() -> Store:
    return Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")


class _FakeHub:
    """Un hub finto: nessuna chiamata a pagamento reale nei test (T-007)."""

    def __init__(self, error: str = "") -> None:
        self.error = error
        self.calls: list[tuple[str, str]] = []

    def say_to_agent(self, agent_id: str, text: str) -> dict:
        self.calls.append((agent_id, text))
        if self.error:
            return {"error": self.error}
        return {"jobId": "job-1"}


def _row(**overrides) -> dict:
    base = {
        "id": "s1",
        "agentId": "a1",
        "kind": "economy",
        "priority": "normal",
        "deadlineUtc": "",
        "provider": "deepseek",
        "model": "deepseek-v4-pro",
        "maxEstimatedCost": 0.0,
        "nextRun": 0.0,
        "userTimezone": "Europe/Rome",
        "status": "",
    }
    base.update(overrides)
    return base


class TestNextEconomyWindow(unittest.TestCase):
    """Requisito 2: la prossima finestra viene dal calendario di T-006."""

    def test_weekday_peak_schedules_into_the_off_peak_window(self):
        decision = schedules.economy_decision(_row(), WEEKDAY_PEAK.timestamp())
        self.assertFalse(decision["immediate"])
        self.assertGreater(decision["savingPct"], 0)

    def test_weekday_off_peak_runs_now(self):
        decision = schedules.economy_decision(_row(), WEEKDAY_OFF_PEAK.timestamp())
        self.assertTrue(decision["immediate"])
        self.assertEqual(decision["savingPct"], 0.0)

    def test_saturday_runs_now(self):
        decision = schedules.economy_decision(_row(), SATURDAY.timestamp())
        self.assertTrue(decision["immediate"])

    def test_sunday_runs_now(self):
        decision = schedules.economy_decision(_row(), SUNDAY.timestamp())
        self.assertTrue(decision["immediate"])

    def test_deadline_before_the_window_wins_over_the_saving(self):
        tight = dict(_row(), deadlineUtc="2026-09-28T02:30:00Z")
        decision = schedules.economy_decision(tight, WEEKDAY_PEAK.timestamp())
        self.assertTrue(decision["immediate"])
        self.assertIn("scadenza", decision["reason"])

    def test_urgent_priority_always_runs_now(self):
        urgent = dict(_row(), priority="urgent")
        decision = schedules.economy_decision(urgent, WEEKDAY_PEAK.timestamp())
        self.assertTrue(decision["immediate"])
        self.assertIn("urgenza", decision["reason"])


class TestDstChangeover(unittest.TestCase):
    """Il cambio d'ora del 25/10/2026 in Europe/Rome non deve rompere la vista locale."""

    def test_before_and_after_the_clock_change(self):
        before = dt.datetime(2026, 10, 25, 0, 30, tzinfo=dt.timezone.utc)
        after = dt.datetime(2026, 10, 25, 1, 30, tzinfo=dt.timezone.utc)
        local_before = schedules.to_local_iso(before.timestamp(), "Europe/Rome")
        local_after = schedules.to_local_iso(after.timestamp(), "Europe/Rome")
        self.assertTrue(local_before.endswith("+02:00"))
        self.assertTrue(local_after.endswith("+01:00"))


class TestAdviceThresholds(unittest.TestCase):
    """Requisito 3: soglie di consiglio 10/30/60% (RFC-004 §3)."""

    def test_thresholds(self):
        self.assertEqual(schedules.savings_advice(5), "esegui_ora")
        self.assertEqual(schedules.savings_advice(9.9), "esegui_ora")
        self.assertEqual(schedules.savings_advice(10), "proponi")
        self.assertEqual(schedules.savings_advice(29.9), "proponi")
        self.assertEqual(schedules.savings_advice(30), "consiglia")
        self.assertEqual(schedules.savings_advice(59.9), "consiglia")
        self.assertEqual(schedules.savings_advice(60), "evidenzia")


class TestRecompute(unittest.TestCase):
    """Requisito 4: ricalcolo 5 minuti prima, mai una partenza oltre soglia."""

    def _scheduled_row(self, store, max_cost: float) -> dict:
        agent = store.add_agent(name="Dora", provider="deepseek", model="deepseek-v4-pro")
        row = store.add_schedule(
            agent["id"],
            "fai qualcosa",
            kind="economy",
            provider="deepseek",
            model="deepseek-v4-pro",
            max_estimated_cost=max_cost,
        )
        # Simula una pianificazione gia' fatta, in partenza fra 3 minuti in
        # una finestra fuori picco.
        near = WEEKDAY_OFF_PEAK.timestamp() + 180
        return store.update_schedule(
            row["id"],
            nextRun=near,
            status="scheduled_economy_window",
            estimatedCostNow=0.01,
            estimatedCostScheduled=0.001,
        )

    def test_price_within_ceiling_becomes_ready(self):
        store = _store()
        row = self._scheduled_row(store, max_cost=1.0)
        sched = schedules.Scheduler(store, _FakeHub(), lambda x: None)
        sched._recompute_one(row, WEEKDAY_OFF_PEAK.timestamp())
        updated = store.schedule(row["id"])
        self.assertEqual(updated["status"], "ready_to_run")

    def test_reschedule_publishes_scheduled_job_rescheduled_on_internal_bus(self):
        from ryzhuk_os.contracts import decode_contract
        from ryzhuk_os.contracts.schedule import ScheduledJobRescheduled

        store = _store()
        row = self._scheduled_row(store, max_cost=0.0000001)
        cognitive_service.SERVICE.inbox._items.clear()
        seen = []
        # in picco, con la finestra economica piu' avanti della partenza prevista
        row = store.update_schedule(row["id"], nextRun=WEEKDAY_PEAK.timestamp() + 60)
        sched = schedules.Scheduler(store, _FakeHub(), seen.append)
        sched._recompute_one(row, WEEKDAY_PEAK.timestamp())
        updated = store.schedule(row["id"])
        self.assertEqual(updated["status"], "rescheduled")
        events = [m for m in seen if m.get("contractType") == "scheduled-job-rescheduled"]
        self.assertEqual(len(events), 1)
        event = decode_contract(events[0])
        self.assertIsInstance(event, ScheduledJobRescheduled)
        self.assertEqual(event.id, row["id"])
        self.assertEqual(
            event.previous_next_run_utc, schedules._utc_iso(WEEKDAY_PEAK.timestamp() + 60)
        )
        self.assertEqual(event.new_next_run_utc, schedules._utc_iso(updated["nextRun"]))
        self.assertGreater(event.new_next_run_utc, event.previous_next_run_utc)
        self.assertEqual(
            event.reason, "prezzo cambiato oltre il tetto: prossima finestra economica"
        )

    def test_price_worse_than_ceiling_never_starts_automatically(self):
        store = _store()
        # qualunque prezzo la supera
        row = self._scheduled_row(store, max_cost=0.0000001)
        cognitive_service.SERVICE.inbox._items.clear()
        sched = schedules.Scheduler(store, _FakeHub(), lambda x: None)
        sched._recompute_one(row, WEEKDAY_OFF_PEAK.timestamp())
        updated = store.schedule(row["id"])
        self.assertIn(updated["status"], ("waiting_confirmation", "rescheduled"))
        if updated["status"] == "waiting_confirmation":
            self.assertTrue(updated["requiresConfirmation"])
            pending = [i for i in cognitive_service.SERVICE.inbox.pending() if i.kind == "cost"]
            self.assertTrue(any(f"schedule:{row['id']}" == i.resource_ref for i in pending))
        # In nessun caso la partenza resta quella originale col prezzo
        # peggiorato.
        self.assertNotEqual(updated["nextRun"], row["nextRun"])


class TestRestartRecovery(unittest.TestCase):
    """Requisito 6: recupero al riavvio solo per `economy`."""

    def test_open_window_and_deadline_ok_runs_immediately(self):
        store = _store()
        agent = store.add_agent(name="Dora", provider="deepseek", model="deepseek-v4-pro")
        row = store.add_schedule(
            agent["id"],
            "fai qualcosa",
            kind="economy",
            provider="deepseek",
            model="deepseek-v4-pro",
        )
        row = store.update_schedule(
            row["id"],
            nextRun=WEEKDAY_OFF_PEAK.timestamp() - 3600,
            status="scheduled_economy_window",
        )
        sched = schedules.Scheduler(store, _FakeHub(), lambda x: None)
        sched._recover_economy(row, WEEKDAY_OFF_PEAK.timestamp())
        updated = store.schedule(row["id"])
        self.assertEqual(updated["status"], "ready_to_run")
        self.assertAlmostEqual(updated["nextRun"], WEEKDAY_OFF_PEAK.timestamp(), delta=1)

    def test_closed_window_gets_rescheduled_with_an_alert(self):
        store = _store()
        agent = store.add_agent(name="Dora", provider="deepseek", model="deepseek-v4-pro")
        row = store.add_schedule(
            agent["id"],
            "fai qualcosa",
            kind="economy",
            provider="deepseek",
            model="deepseek-v4-pro",
        )
        missed_during_peak = WEEKDAY_PEAK.timestamp() - 3600
        row = store.update_schedule(
            row["id"], nextRun=missed_during_peak, status="scheduled_economy_window"
        )
        alerts_seen = []
        sched = schedules.Scheduler(store, _FakeHub(), lambda x: None)
        sched._alert = lambda testo, livello="info", **extra: alerts_seen.append(testo)
        sched._recover_economy(row, WEEKDAY_PEAK.timestamp())
        updated = store.schedule(row["id"])
        self.assertIn(updated["status"], ("rescheduled", "ready_to_run"))
        self.assertTrue(alerts_seen)


class TestNonEconomyRegression(unittest.TestCase):
    """Le pianificazioni esistenti (kind == '') restano invariate."""

    def test_simple_every_minutes_schedule_is_unaffected(self):
        store = _store()
        agent = store.add_agent(name="Dora", provider="deepseek", model="deepseek-v4-pro")
        row = store.add_schedule(agent["id"], "controlla", every_min=5)
        sched = schedules.Scheduler(store, _FakeHub(), lambda x: None)
        sched.plan_all()
        planned = store.schedule(row["id"])
        self.assertGreater(planned["nextRun"], 0)
        self.assertEqual(planned["kind"], "")
        self.assertEqual(planned["status"], "")

    def test_simple_schedule_still_fires_and_reschedules(self):
        store = _store()
        agent = store.add_agent(name="Dora", provider="deepseek", model="deepseek-v4-pro")
        row = store.add_schedule(agent["id"], "controlla", every_min=5, next_run=1.0)
        hub = _FakeHub()
        sched = schedules.Scheduler(store, hub, lambda x: None)
        why = sched.fire(store.schedule(row["id"]))
        self.assertEqual(why, "partito")
        updated = store.schedule(row["id"])
        self.assertGreater(updated["nextRun"], 0)
        self.assertEqual(hub.calls, [(agent["id"], "controlla")])


if __name__ == "__main__":
    unittest.main()
