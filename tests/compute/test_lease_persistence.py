"""Persistenza delle lease, scheduler del watchdog, executor reale (Task 17c).

Copre i tre limiti dichiarati nella chiusura del Task 17b:

1. Le lease sopravvivono a un riavvio: `LeaseManager(store)` rispecchia su SQLite
   e ricostruisce i contratti.
2. Il watchdog ha un tick autonomo: `WatchdogScheduler` chiama `sweep` a
   intervalli regolari senza che nessun client locale sia coinvolto, e persiste
   il costo corrente.
3. L'executor reale è iniettato: `compute.api.desktop_executor` collega
   `DesktopActionExecutor` al gate, quindi `execute_action` esegue (o rifiuta)
   invece di sollevare `ControlError`.
"""

from __future__ import annotations

import threading
import time
import unittest
from decimal import Decimal

from ryzhuk_os.action_executor import DesktopActionExecutor
from ryzhuk_os.compute.broker import ComputeBroker
from ryzhuk_os.compute.control import ControlError, ControlService, WatchdogScheduler
from ryzhuk_os.compute.lease_manager import LeaseManager
from ryzhuk_os.compute.provider import ProviderRegistry
from ryzhuk_os.contracts.compute import ComputeLease, LeaseState
from ryzhuk_os.store import Store

from .test_control_service import FakeProvider, _AllowGate, desktop_action, request


def a_lease(lease_id: str = "lease-persist", *, state: LeaseState = LeaseState.RUNNING):
    return ComputeLease(
        id=lease_id,
        request_id="req-" + lease_id,
        offer_id="off-" + lease_id,
        provider="cloudmock",
        owner_id="owner-1",
        budget_usd=Decimal("10.00"),
        expires_at="duration-1h",
        allowed_operations=("stop", "suspend", "snapshot"),
        resource_id="res-1",
        state=state,
    )


class _MemoryStore:
    """Uno store minimo: solo l'interfaccia che il manager usa."""

    def __init__(self):
        self.saved: dict[str, ComputeLease] = {}
        self.watches: dict[str, dict] = {}
        self.controls: dict[str, str] = {}

    def save_lease(self, lease):
        self.saved[lease.id] = lease

    def leases(self):
        return list(self.saved.values())

    def save_lease_watch(self, lease_id, *, hourly_usd, elapsed_hours):
        self.watches[lease_id] = {
            "hourly_usd": hourly_usd,
            "elapsed_hours": elapsed_hours,
        }

    def lease_watches(self):
        return [
            {
                "id": key,
                "hourly_usd": value["hourly_usd"],
                "elapsed_hours": value["elapsed_hours"],
            }
            for key, value in self.watches.items()
        ]

    def save_control(self, key, value):
        self.controls[key] = value

    def control(self, key):
        return self.controls.get(key)

    def delete_control(self, key):
        self.controls.pop(key, None)


class TestLeasePersistence(unittest.TestCase):
    def test_manager_without_store_stays_in_memory(self):
        manager = LeaseManager()

        manager.put(a_lease())

        self.assertEqual(len(manager.all()), 1)

    def test_lease_survives_a_restart(self):
        store = _MemoryStore()
        first = LeaseManager(store)
        first.put(a_lease())

        # Simula un riavvio: un manager nuovo sullo stesso store.
        second = LeaseManager(store)
        restored = second.get("lease-persist")

        self.assertIsNotNone(restored)
        self.assertEqual(restored.state, LeaseState.RUNNING)
        self.assertEqual(restored.budget_usd, Decimal("10.00"))

    def test_transition_is_persisted(self):
        store = _MemoryStore()
        manager = LeaseManager(store)
        manager.put(a_lease(state=LeaseState.PROVISIONING))

        manager.transition("lease-persist", LeaseState.BOOTSTRAPPING)

        self.assertEqual(
            LeaseManager(store).get("lease-persist").state, LeaseState.BOOTSTRAPPING
        )

    def test_broken_store_does_not_break_the_manager(self):
        class Broken:
            def save_lease(self, lease):
                raise RuntimeError("disco pieno")

            def leases(self):
                raise RuntimeError("disco illeggibile")

            def save_lease_watch(self, lease_id, *, hourly_usd, elapsed_hours):
                raise RuntimeError("disco pieno")

            def lease_watches(self):
                raise RuntimeError("disco illeggibile")

        manager = LeaseManager(Broken())

        manager.put(a_lease())
        manager.transition("lease-persist", LeaseState.SUSPENDED)

        self.assertEqual(manager.get("lease-persist").state, LeaseState.SUSPENDED)

    def test_sqlite_round_trip(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "hub.sqlite3"
            first_store = Store(path)
            first = LeaseManager(first_store)
            first.put(a_lease())
            first_store.close()

            second_store = Store(path)
            try:
                second = LeaseManager(second_store)
                self.assertIsNotNone(second.get("lease-persist"))
                self.assertEqual(second.get("lease-persist").provider, "cloudmock")
            finally:
                second_store.close()

    def test_sqlite_watch_round_trip(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "hub.sqlite3"
            store = Store(path)
            try:
                manager = LeaseManager(store)
                manager.put(a_lease())
                store.save_lease_watch(
                    "lease-persist", hourly_usd=Decimal("2.50"), elapsed_hours=3.0
                )

                watches = store.lease_watches()

                self.assertEqual(len(watches), 1)
                self.assertEqual(watches[0]["id"], "lease-persist")
                self.assertAlmostEqual(
                    float(watches[0]["elapsed_hours"]), 3.0, places=3
                )
            finally:
                store.close()


class TestWatchdogScheduler(unittest.TestCase):
    def test_scheduler_ticks_without_any_client(self):
        calls: list[float] = []

        scheduler = WatchdogScheduler(
            lambda hours: calls.append(hours) or {}, interval=1.0
        )
        scheduler.start()
        try:
            deadline = time.time() + 3.0
            while not calls and time.time() < deadline:
                time.sleep(0.05)
        finally:
            scheduler.stop()

        self.assertTrue(calls, "il watchdog deve tickare da solo")
        self.assertFalse(scheduler.running, "stop() deve fermare il thread")

    def test_status_shape(self):
        scheduler = WatchdogScheduler(lambda hours: {}, interval=5.0)

        status = scheduler.status()

        self.assertEqual(status["intervalSeconds"], 5.0)
        self.assertFalse(status["running"])
        self.assertEqual(status["ticks"], 0)

    def test_tick_once_is_testable_in_isolation(self):
        seen: list[float] = []
        scheduler = WatchdogScheduler(
            lambda hours: seen.append(hours) or {"terminated": []}, interval=1.0
        )
        scheduler.start()

        scheduler.tick_once(now=scheduler._started_at + 3600.0)
        scheduler.stop()

        self.assertEqual(len(seen), 1)
        self.assertAlmostEqual(seen[0], 1.0, places=3)

    def test_a_broken_tick_is_recorded_not_fatal(self):
        def explode(_hours):
            raise RuntimeError("provider giù")

        scheduler = WatchdogScheduler(explode, interval=1.0)

        result = scheduler.tick_once()

        self.assertEqual(result, {"terminated": [], "suspended": []})
        self.assertIn("provider giù", scheduler.status()["lastError"])

    def test_start_is_idempotent(self):
        scheduler = WatchdogScheduler(lambda hours: {}, interval=5.0)
        scheduler.start()
        thread = scheduler._thread
        scheduler.start()

        try:
            self.assertIs(scheduler._thread, thread)
        finally:
            scheduler.stop()

    def test_service_exposes_the_scheduler(self):
        service = ControlService(gate=_AllowGate())

        self.assertFalse(service.watchdog_status()["running"])
        service.start_watchdog(interval=1.0)
        try:
            self.assertTrue(service.watchdog_status()["running"])
            self.assertTrue(service.control_state()["watchdog"]["running"])
        finally:
            service.stop_watchdog()
        self.assertFalse(service.watchdog_status()["running"])


class TestServiceResumesWatches(unittest.TestCase):
    def test_control_service_restores_persisted_watch(self):
        store = _MemoryStore()
        registry = ProviderRegistry()
        registry.register(FakeProvider())
        broker = ComputeBroker(registry, store=store)
        req = request("req-resume")
        lease = broker.provision(req, broker.quote(req)[0])

        first = ControlService(gate=_AllowGate(), leases=broker.leases, store=store)
        first.register_lease(
            lease.id, hourly_usd=Decimal("5.00"), budget_usd=Decimal("10.00")
        )
        first.sweep(elapsed_hours=2.0)

        # Riavvio: manager nuovo dallo stesso store, servizio nuovo.
        resumed_broker = ComputeBroker(registry, store=store)
        resumed = ControlService(
            gate=_AllowGate(), leases=resumed_broker.leases, store=store
        )
        row = resumed.control_state()["leases"][0]

        self.assertEqual(row["id"], lease.id)
        self.assertEqual(row["budgetUsd"], "10.00")
        self.assertEqual(row["estimatedUsd"], "10.00")

    def test_sweep_persists_elapsed_cost(self):
        store = _MemoryStore()
        service = ControlService(
            gate=_AllowGate(), leases=LeaseManager(store), store=store
        )
        service.register_lease(
            "lease-persist", hourly_usd=Decimal("3.00"), budget_usd=Decimal("100.00")
        )

        service.sweep(elapsed_hours=4.0)

        self.assertEqual(store.watches["lease-persist"]["elapsed_hours"], 4.0)

    def test_control_state_declares_persistence(self):
        with_store = ControlService(gate=_AllowGate(), store=_MemoryStore())
        without = ControlService(gate=_AllowGate())

        self.assertTrue(with_store.control_state()["persistent"])
        self.assertFalse(without.control_state()["persistent"])


class TestEnsureLease(unittest.TestCase):
    """Una lease iscritta a mano deve poter essere mossa dal watchdog."""

    def test_ensure_lease_creates_a_ready_lease(self):
        service = ControlService(gate=_AllowGate(), leases=LeaseManager())

        lease = service.ensure_lease(
            "manuale-1", hourly_usd=Decimal("1.00"), budget_usd=Decimal("2.00")
        )

        self.assertEqual(lease.state, LeaseState.READY)
        self.assertEqual(service.lease_state("manuale-1"), LeaseState.READY)

    def test_ensure_lease_is_idempotent(self):
        service = ControlService(gate=_AllowGate(), leases=LeaseManager())
        first = service.ensure_lease(
            "manuale-2", hourly_usd=Decimal("1.00"), budget_usd=Decimal("2.00")
        )
        service.ensure_lease(
            "manuale-2", hourly_usd=Decimal("9.00"), budget_usd=Decimal("99.00")
        )

        # La seconda chiamata non riscrive budget né provider.
        self.assertEqual(service.lease_state("manuale-2"), LeaseState.READY)
        self.assertEqual(first.budget_usd, Decimal("2.00"))

    def test_manual_lease_is_terminated_on_budget_by_a_tick(self):
        service = ControlService(gate=_AllowGate(), leases=LeaseManager())
        service.ensure_lease(
            "manuale-3", hourly_usd=Decimal("1.00"), budget_usd=Decimal("2.00")
        )
        service.register_lease(
            "manuale-3", hourly_usd=Decimal("1.00"), budget_usd=Decimal("2.00")
        )

        outcome = service.sweep(elapsed_hours=5.0)

        self.assertIn("manuale-3", outcome["terminated"])
        self.assertEqual(
            service.lease_state("manuale-3"), LeaseState.TERMINATION_UNCONFIRMED
        )

    def test_ensure_lease_without_manager_refuses_explicitly(self):
        service = ControlService(gate=_AllowGate())

        with self.assertRaises(ControlError):
            service.ensure_lease(
                "manuale-4", hourly_usd=Decimal("1.00"), budget_usd=Decimal("2.00")
            )


class TestKillSwitchPersistence(unittest.TestCase):
    """Un riavvio non deve riattivare l'automazione per conto suo."""

    def test_kill_switch_survives_a_restart(self):
        store = _MemoryStore()
        first = ControlService(gate=_AllowGate(), store=store)
        first.kill_switch(reason="operatore")

        second = ControlService(gate=_AllowGate(), store=store)

        self.assertTrue(second.control_state()["killSwitch"]["active"])
        self.assertEqual(second.control_state()["killSwitch"]["reason"], "operatore")
        self.assertTrue(second.automation_paused())

    def test_released_kill_switch_stays_released(self):
        store = _MemoryStore()
        first = ControlService(gate=_AllowGate(), store=store)
        first.kill_switch(reason="operatore")
        first.release_kill_switch()

        second = ControlService(gate=_AllowGate(), store=store)

        self.assertFalse(second.control_state()["killSwitch"]["active"])

    def test_restored_kill_switch_still_blocks_actions(self):
        store = _MemoryStore()
        ControlService(gate=_AllowGate(), store=store).kill_switch(reason="operatore")

        restored = ControlService(gate=_AllowGate(), store=store)
        ok, why = restored.authorize_action(desktop_action())

        self.assertFalse(ok)
        self.assertIn("kill switch", why)

    def test_restored_kill_switch_stops_the_real_executor(self):
        store = _MemoryStore()
        ControlService(
            gate=_AllowGate(),
            store=store,
            executor=DesktopActionExecutor(gate=_AllowGate()),
        ).kill_switch(reason="operatore")

        restored = ControlService(
            gate=_AllowGate(),
            store=store,
            executor=DesktopActionExecutor(gate=_AllowGate()),
        )
        result = restored.execute_action(desktop_action())

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "cancelled")


class TestRealExecutorWiring(unittest.TestCase):
    """L'executor reale è iniettato: niente più `ControlError` a runtime."""

    def test_desktop_executor_factory_returns_a_real_executor(self):
        from ryzhuk_os.compute.api import desktop_executor

        executor = desktop_executor(_AllowGate())

        self.assertIsInstance(executor, DesktopActionExecutor)

    def test_execute_action_runs_through_the_injected_executor(self):
        from unittest import mock

        service = ControlService(
            gate=_AllowGate(), executor=DesktopActionExecutor(gate=_AllowGate())
        )

        with mock.patch("ryzhuk_os.desktop.act", return_value={"detail": "clic fatto"}):
            result = service.execute_action(desktop_action())

        self.assertTrue(result["ok"])
        self.assertEqual(result["detail"], "clic fatto")

    def test_execute_action_refuses_when_gate_denies(self):
        class Deny:
            def check(self, agent, key, detail="", subkey=""):
                raise RuntimeError("permesso spento")

        service = ControlService(
            gate=_AllowGate(), executor=DesktopActionExecutor(gate=Deny())
        )

        result = service.execute_action(desktop_action())

        self.assertFalse(result["ok"])
        self.assertIn("spento", result["detail"])

    def test_kill_switch_stops_the_real_executor(self):
        executor = DesktopActionExecutor(gate=_AllowGate())
        service = ControlService(gate=_AllowGate(), executor=executor)

        service.kill_switch(reason="operatore")
        result = service.execute_action(desktop_action())

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "cancelled")

    def test_release_resets_the_real_executor(self):
        from unittest import mock

        executor = DesktopActionExecutor(gate=_AllowGate())
        service = ControlService(gate=_AllowGate(), executor=executor)
        service.kill_switch(reason="operatore")
        service.release_kill_switch()

        with mock.patch("ryzhuk_os.desktop.act", return_value={"detail": "ok"}):
            result = service.execute_action(desktop_action())

        self.assertTrue(result["ok"])

    def test_executor_is_shared_with_the_arbiter(self):
        """Il kill switch ferma l'automazione: nessun thread residuo muove input."""
        service = ControlService(
            gate=_AllowGate(), executor=DesktopActionExecutor(gate=_AllowGate())
        )
        service.kill_switch(reason="operatore")

        self.assertTrue(service.automation_paused())
        self.assertTrue(service._executor._emergency_stop)


class TestSchedulerThreadSafety(unittest.TestCase):
    def test_ticks_do_not_fire_during_stop(self):
        scheduler = WatchdogScheduler(lambda hours: {}, interval=1.0)
        scheduler.start()

        scheduler.stop(timeout=3.0)

        self.assertFalse(scheduler.running)

    def test_concurrent_sweeps_do_not_corrupt_state(self):
        service = ControlService(gate=_AllowGate(), leases=LeaseManager())
        service.register_lease(
            "l1", hourly_usd=Decimal("1.00"), budget_usd=Decimal("100.00")
        )
        # Una lease viva ma non ancora `running`: il tick la porta a running.
        service._leases.put(a_lease("l1", state=LeaseState.READY))
        errors: list[BaseException] = []

        def hammer():
            try:
                for _ in range(50):
                    service.sweep(elapsed_hours=0.1)
                    service.control_state()
            except BaseException as error:  # noqa: BLE001 - il test raccoglie tutto
                errors.append(error)

        threads = [threading.Thread(target=hammer) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        self.assertEqual(service.control_state()["leases"][0]["state"], "running")


if __name__ == "__main__":
    unittest.main()
