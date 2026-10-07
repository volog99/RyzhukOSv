import unittest

from ryzhuk_os.health import HealthCheck, overall_status, summarize


class TestHealth(unittest.TestCase):
    def test_all_healthy_is_healthy(self):
        checks = [HealthCheck("voice", "healthy"), HealthCheck("gpu", "healthy")]
        self.assertEqual(overall_status(checks), "healthy")

    def test_any_unavailable_is_unavailable(self):
        checks = [HealthCheck("voice", "healthy"), HealthCheck("gpu", "unavailable")]
        self.assertEqual(overall_status(checks), "unavailable")

    def test_degraded_wins_over_healthy(self):
        checks = [HealthCheck("voice", "healthy"), HealthCheck("disk", "degraded")]
        self.assertEqual(overall_status(checks), "degraded")

    def test_an_unknown_status_is_rejected(self):
        with self.assertRaises(ValueError):
            HealthCheck("x", "magico")

    def test_summarize_groups_components_by_status(self):
        summary = summarize(
            [HealthCheck("voice", "healthy"), HealthCheck("gpu", "unavailable")]
        )
        self.assertEqual(summary["status"], "unavailable")
        self.assertEqual(summary["components"]["unavailable"], ["gpu"])

    def test_empty_checks_are_unavailable(self):
        self.assertEqual(overall_status([]), "unavailable")


if __name__ == "__main__":
    unittest.main()
