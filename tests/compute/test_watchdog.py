"""Budget, watchdog e residue (Task 13).

Include il Review Focus test 2: `test_cloud_watchdog_survives_client_disconnect`.
"""

from __future__ import annotations

import unittest
from decimal import Decimal

from ryzhuk_os.compute.watchdog import CostTracker, ResidueScanner, Watchdog
from ryzhuk_os.contracts.compute import BillingState, LeaseState


class TestCostTracker(unittest.TestCase):
    def test_estimated_total(self):
        cost = CostTracker(hourly_usd=Decimal("2.00"), elapsed_hours=1.5)
        self.assertEqual(cost.estimated_total_usd, Decimal("3.00"))

    def test_finalize_sets_billing_state(self):
        cost = CostTracker()
        self.assertEqual(cost.billing_state, BillingState.ESTIMATED)
        cost.finalize()
        self.assertEqual(cost.billing_state, BillingState.FINALIZED)


class TestCloudWatchdogSurvivesClientDisconnect(unittest.TestCase):
    def test_cloud_watchdog_survives_client_disconnect(self):
        # Il watchdog è un oggetto indipendente: nessun riferimento al client/UI.
        # Termina per budget/scadenza anche senza client locale.
        cost = CostTracker(hourly_usd=Decimal("10.00"), elapsed_hours=5.0)
        watchdog = Watchdog(
            budget_usd=Decimal("40.00"), deadline=float("inf"), idle_timeout=600.0
        )
        self.assertEqual(watchdog.check(cost), LeaseState.TERMINATION_UNCONFIRMED)

    def test_deadline_terminates_even_without_client(self):
        cost = CostTracker()
        watchdog = Watchdog(
            budget_usd=Decimal("1000"), deadline=100.0, idle_timeout=600.0, _now=200.0
        )
        self.assertEqual(watchdog.check(cost), LeaseState.TERMINATION_UNCONFIRMED)

    def test_idle_suspends_not_terminates(self):
        cost = CostTracker()
        watchdog = Watchdog(
            budget_usd=Decimal("1000"),
            deadline=float("inf"),
            idle_timeout=60.0,
            _now=100.0,
        )
        # idle da 100s > 60s timeout: stop (sospeso), non terminate
        self.assertEqual(watchdog.check(cost, idle_since=0.0), LeaseState.SUSPENDED)

    def test_within_budget_and_deadline_keeps_running(self):
        cost = CostTracker(hourly_usd=Decimal("1.00"), elapsed_hours=1.0)
        watchdog = Watchdog(
            budget_usd=Decimal("100"), deadline=float("inf"), idle_timeout=600.0
        )
        self.assertEqual(watchdog.check(cost), LeaseState.RUNNING)


class TestBillingFinalizedDistinctFromTerminated(unittest.TestCase):
    def test_terminated_lease_billing_is_distinct(self):
        # `terminated` (stato lease) ≠ `finalized` (stato fatturazione).
        from ryzhuk_os.contracts.compute import ComputeLease

        lease = ComputeLease(
            id="l1",
            request_id="r",
            offer_id="o",
            provider="aws",
            owner_id="owner",
            budget_usd=Decimal("10"),
            expires_at="x",
            allowed_operations=("stop",),
            state=LeaseState.TERMINATED,
            billing_state=BillingState.FINALIZED,
        )
        self.assertEqual(lease.state, LeaseState.TERMINATED)
        self.assertEqual(lease.billing_state, BillingState.FINALIZED)
        self.assertNotEqual(lease.state.value, lease.billing_state.value)


class TestResidueScanner(unittest.TestCase):
    def test_no_residue_is_clean(self):
        scanner = ResidueScanner()
        self.assertTrue(scanner.scan(lambda lease_id: False, "l1"))
        self.assertEqual(scanner.leaked(), [])

    def test_residue_is_flagged(self):
        scanner = ResidueScanner()
        self.assertFalse(scanner.scan(lambda lease_id: True, "l1"))
        self.assertIn("l1", scanner.leaked())


if __name__ == "__main__":
    unittest.main()
