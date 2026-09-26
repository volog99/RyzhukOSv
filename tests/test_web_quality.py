import unittest

from ryzhuk_os.contracts.work_order import RiskLevel
from ryzhuk_os.web_quality import assess


def healthy(risk=RiskLevel.LOW):
    return assess(
        source_text="codice pulito",
        dependencies=("fastapi",),
        allowed_dependencies=("fastapi", "jinja2"),
        critical_accessibility_violations=0,
        metrics={"lcpMs": 1800.0, "inpMs": 120.0, "cls": 0.05},
        critical_security_findings=(),
        staging_ok=True,
        rollback_rehearsed=True,
        risk=risk,
    )


class TestWebQuality(unittest.TestCase):
    def test_a_clean_release_passes_every_check(self):
        report = healthy()
        self.assertTrue(report.passed)
        self.assertEqual(len(report.checks), 7)
        self.assertEqual(report.failures, ())

    def test_a_secret_fails_the_gate(self):
        report = assess(
            source_text="chiave sk-live-1234567890", secrets={"K": "sk-live-1234567890"}
        )
        self.assertFalse(report.passed)
        self.assertIn("secrets", [check.name for check in report.failures])

    def test_an_unknown_dependency_fails_the_gate(self):
        report = assess(
            dependencies=("fastapi", "pkg-sospetto"),
            allowed_dependencies=("fastapi",),
        )
        self.assertFalse(report.passed)
        failures = {check.name: check for check in report.failures}
        self.assertIn("pkg-sospetto", failures["dependencies"].detail)

    def test_critical_accessibility_violations_fail(self):
        report = assess(critical_accessibility_violations=2)
        failures = {check.name: check for check in report.failures}
        self.assertIn("accessibility", failures)

    def test_missing_performance_data_fails(self):
        report = assess(metrics={})
        failures = {check.name: check for check in report.failures}
        self.assertIn("performance", failures)
        self.assertIn("dati mancanti", failures["performance"].detail)

    def test_over_budget_metrics_fail(self):
        report = assess(metrics={"lcpMs": 3000.0, "inpMs": 120.0, "cls": 0.05})
        failures = {check.name: check for check in report.failures}
        self.assertIn("performance", failures)
        self.assertIn("lcpMs", failures["performance"].detail)

    def test_a_critical_security_finding_fails(self):
        report = assess(critical_security_findings=("xss-riflessa",))
        failures = {check.name: check for check in report.failures}
        self.assertIn("security", failures)

    def test_rollback_is_required_only_for_high_risk(self):
        self.assertTrue(healthy(RiskLevel.LOW).passed)
        low_unrehearsed = assess(
            source_text="codice pulito",
            dependencies=("fastapi",),
            allowed_dependencies=("fastapi",),
            metrics={"lcpMs": 1800.0, "inpMs": 120.0, "cls": 0.05},
            staging_ok=True,
            rollback_rehearsed=False,
            risk=RiskLevel.LOW,
        )
        self.assertTrue(low_unrehearsed.passed)
        high = assess(
            source_text="codice pulito",
            dependencies=("fastapi",),
            allowed_dependencies=("fastapi",),
            metrics={"lcpMs": 1800.0, "inpMs": 120.0, "cls": 0.05},
            staging_ok=True,
            rollback_rehearsed=False,
            risk=RiskLevel.HIGH,
        )
        self.assertFalse(high.passed)
        self.assertIn("rollback", [check.name for check in high.failures])

    def test_staging_must_be_verified(self):
        report = assess(staging_ok=False)
        failures = {check.name: check for check in report.failures}
        self.assertIn("staging", failures)


if __name__ == "__main__":
    unittest.main()
