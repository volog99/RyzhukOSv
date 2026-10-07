import unittest

from ryzhuk_os.contracts.improvement import AutonomyClass
from ryzhuk_os.governor_control import (
    GovernanceState,
    GovernorMode,
    Outcome,
    assess_outcome,
    can_promote,
    compare_baseline,
    detect_degradation,
    mode_for,
)

HEALTHY = GovernanceState(telemetry_ok=True, ledger_ok=True, verifier_ok=True)


class TestGovernorMode(unittest.TestCase):
    def test_mode_follows_autonomy_class(self):
        self.assertEqual(
            mode_for(AutonomyClass.OBSERVATION, HEALTHY), GovernorMode.OBSERVER
        )
        self.assertEqual(
            mode_for(AutonomyClass.SAFE_OPTIMIZATION, HEALTHY), GovernorMode.AUTONOMOUS
        )
        self.assertEqual(
            mode_for(AutonomyClass.REVERSIBLE_EXPERIMENT, HEALTHY), GovernorMode.SANDBOX
        )
        self.assertEqual(
            mode_for(AutonomyClass.CONTROLLED_CHANGE, HEALTHY), GovernorMode.SANDBOX
        )
        self.assertEqual(
            mode_for(AutonomyClass.CRITICAL_ACTION, HEALTHY), GovernorMode.OBSERVER
        )

    def test_lost_telemetry_forces_observer_mode(self):
        degraded = GovernanceState(telemetry_ok=False, ledger_ok=True, verifier_ok=True)
        self.assertEqual(
            mode_for(AutonomyClass.SAFE_OPTIMIZATION, degraded), GovernorMode.OBSERVER
        )

    def test_lost_verifier_or_ledger_blocks_promotion(self):
        for state in (
            GovernanceState(True, False, True),
            GovernanceState(True, True, False),
        ):
            self.assertEqual(
                mode_for(AutonomyClass.REVERSIBLE_EXPERIMENT, state),
                GovernorMode.OBSERVER,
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


class TestDetectDegradation(unittest.TestCase):
    def test_a_violated_metric_becomes_a_diagnosis(self):
        diagnoses = detect_degradation({"p95": 3.5, "errors": 0}, {"p95": ("lt", 2.0)})
        self.assertEqual(len(diagnoses), 1)
        self.assertEqual(diagnoses[0].metric, "p95")
        self.assertIn("3.5", diagnoses[0].detail)

    def test_healthy_metrics_produce_no_diagnosis(self):
        self.assertEqual(
            detect_degradation(
                {"p95": 1.2, "errors": 0}, {"p95": ("lt", 2.0), "errors": ("eq", 0.0)}
            ),
            (),
        )


class TestCompareBaseline(unittest.TestCase):
    def test_a_negative_delta_means_improvement(self):
        deltas = compare_baseline({"p95": 2.0, "errors": 3}, {"p95": 1.4, "errors": 2})
        self.assertAlmostEqual(deltas["p95"], -0.6)
        self.assertEqual(deltas["errors"], -1)

    def test_only_shared_metrics_are_compared(self):
        self.assertEqual(compare_baseline({"a": 1}, {"b": 2}), {})


if __name__ == "__main__":
    unittest.main()
