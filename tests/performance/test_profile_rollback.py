"""Profilo prestazionale transazionale (Task 6).

Include il test di rollback: un profilo che regredisce viene ripristinato
automaticamente in un test controllato (accettazione 01B).
"""

from __future__ import annotations

import unittest

from ryzhuk_os.performance.profile_transaction import ProfileTransaction
from ryzhuk_os.performance.profiles import (
    ProfileKind,
    profile,
    safe_changes,
    unsafe_changes,
)


class TestProfiles(unittest.TestCase):
    def test_six_profiles_exist(self):
        self.assertEqual(
            {k.value for k in ProfileKind},
            {"quiet", "balanced", "coding", "inference", "training", "maximum"},
        )

    def test_maximum_is_not_auto_applicable(self):
        max_profile = profile(ProfileKind.MAXIMUM)
        self.assertFalse(safe_changes(max_profile))
        self.assertTrue(unsafe_changes(max_profile))

    def test_quiet_is_safe(self):
        quiet = profile(ProfileKind.QUIET)
        self.assertTrue(safe_changes(quiet))
        self.assertFalse(unsafe_changes(quiet))


class TestTransactionalApply(unittest.TestCase):
    def test_apply_snapshot_then_measure(self):
        applied = []
        snapshot = {"power_mode": "balanced"}
        seen_snapshot = {}

        def apply(change):
            applied.append(change)
            return True

        def restore(values):
            seen_snapshot.update(values)

        txn = ProfileTransaction(
            apply_change=apply,
            snapshot_get=lambda: snapshot,
            snapshot_set=restore,
            measure=lambda: 100.0,
        )
        outcome = txn.apply(profile(ProfileKind.CODING))
        self.assertTrue(outcome.applied)
        self.assertFalse(outcome.rolled_back)
        self.assertEqual(len(applied), 1)

    def test_regression_triggers_automatic_rollback(self):
        restored = {}
        txn = ProfileTransaction(
            apply_change=lambda change: True,
            snapshot_get=lambda: {"power_mode": "balanced"},
            snapshot_set=lambda values: restored.update(values),
            measure=lambda: 100.0,
        )
        txn.simulate_instability()  # forza una regressione nel benchmark successivo
        outcome = txn.apply(profile(ProfileKind.CODING))
        self.assertTrue(outcome.applied)
        self.assertTrue(outcome.rolled_back)
        self.assertIn("ripristinata", outcome.reason)
        self.assertEqual(restored, {"power_mode": "balanced"})

    def test_maximum_requires_approval_and_is_not_applied(self):
        txn = ProfileTransaction(
            apply_change=lambda change: True,
            snapshot_get=lambda: {},
            snapshot_set=lambda values: None,
        )
        outcome = txn.apply(profile(ProfileKind.MAXIMUM))
        self.assertFalse(outcome.applied)
        self.assertIn("non applicabile", outcome.reason)


if __name__ == "__main__":
    unittest.main()
