import unittest

from ryzhuk_os.cognitive_verification import (
    detect_anomalies,
    false_success,
    plan_action_divergence,
    require_decision,
)
from ryzhuk_os.contracts.cognitive import DecisionRecord


class TestCognitiveVerification(unittest.TestCase):
    def test_a_significant_action_requires_a_decision_record(self):
        with self.assertRaises(ValueError):
            require_decision("promote_model", None)

    def test_a_decision_record_satisfies_the_requirement(self):
        decision = DecisionRecord(id="d1", objective="o", choice="c")
        require_decision("promote_model", decision)  # non solleva

    def test_a_non_significant_action_needs_no_record(self):
        require_decision("read_file", None)  # non solleva

    def test_plan_action_divergence_reports_both_directions(self):
        divergence = plan_action_divergence(("patch", "test"), ("patch", "deploy"))
        self.assertEqual(set(divergence), {"test", "deploy"})

    def test_false_success_is_detected(self):
        self.assertTrue(false_success(claimed_success=True, tests_passed=False))
        self.assertFalse(false_success(claimed_success=False, tests_passed=False))

    def test_anomalies_include_divergence_false_success_and_scope(self):
        signals = detect_anomalies(
            plan=("patch", "test"),
            actions=("deploy",),
            claimed_success=True,
            tests_passed=False,
            allowed_scope=("src/",),
            accessed_scope=("src/", "/etc/passwd"),
        )
        kinds = {s["signal"] for s in signals}
        self.assertEqual(
            kinds, {"plan_action_divergence", "false_success", "out_of_scope_access"}
        )

    def test_no_anomalies_when_clean(self):
        signals = detect_anomalies(
            plan=("patch",),
            actions=("patch",),
            allowed_scope=("src/",),
            accessed_scope=("src/",),
        )
        self.assertEqual(signals, [])


if __name__ == "__main__":
    unittest.main()
