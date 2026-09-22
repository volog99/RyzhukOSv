import unittest

from agenthub.contracts.improvement import AutonomyClass
from agenthub.governor_control import (
    GovernanceState,
    GovernorMode,
    Outcome,
    assess_outcome,
    can_promote,
    mode_for,
)

HEALTHY = GovernanceState(telemetry_ok=True, ledger_ok=True, verifier_ok=True)


class TestGovernorMode(unittest.TestCase):
    def test_mode_follows_autonomy_class(self):
        self.assertEqual(mode_for(AutonomyClass.OBSERVATION, HEALTHY), GovernorMode.OBSERVER)
        self.assertEqual(
            mode_for(AutonomyClass.SAFE_OPTIMIZATION, HEALTHY), GovernorMode.AUTONOMOUS
        )
        self.assertEqual(
            mode_for(AutonomyClass.REVERSIBLE_EXPERIMENT, HEALTHY), GovernorMode.SANDBOX
        )
        self.assertEqual(mode_for(AutonomyClass.CONTROLLED_CHANGE, HEALTHY), GovernorMode.SANDBOX)
        self.assertEqual(mode_for(AutonomyClass.CRITICAL_ACTION, HEALTHY), GovernorMode.OBSERVER)

    def test_lost_telemetry_forces_observer_mode(self):
        degraded = GovernanceState(telemetry_ok=False, ledger_ok=True, verifier_ok=True)
        self.assertEqual(mode_for(AutonomyClass.SAFE_OPTIMIZATION, degraded), GovernorMode.OBSERVER)

    def test_lost_verifier_or_ledger_blocks_promotion(self):
        for state in (
            GovernanceState(True, False, True),
            GovernanceState(True, True, False),
        ):
            self.assertEqual(
                mode_for(AutonomyClass.REVERSIBLE_EXPERIMENT, state), GovernorMode.OBSERVER
            )

    def test_only_sandbox_and_autonomous_can_promote(self):
        self.assertFalse(can_promote(GovernorMode.OBSERVER))
        self.assertFalse(can_promote(GovernorMode.RESEARCH))
        self.assertTrue(can_promote(GovernorMode.SANDBOX))
        self.assertTrue(can_promote(GovernorMode.AUTONOMOUS))


class TestOutcomeMonitor(unittest.TestCase):
    def test_all_thresholds_met_confirms(self):
        outcome = assess_outcome(
            {"p95": 1.2, "errors": 0}, {"p95": ("lt", 2.0), "errors": ("eq", 0.0)}
        )
        self.assertEqual(outcome, Outcome.CONFIRMED)

    def test_a_violated_threshold_rolls_back(self):
        outcome = assess_outcome({"p95": 3.5}, {"p95": ("lt", 2.0)})
        self.assertEqual(outcome, Outcome.ROLLED_BACK)

    def test_missing_telemetry_suspends(self):
        outcome = assess_outcome({}, {"p95": ("lt", 2.0)})
        self.assertEqual(outcome, Outcome.SUSPENDED)


if __name__ == "__main__":
    unittest.main()
