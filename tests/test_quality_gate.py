import unittest
from unittest import mock

from scripts.quality_gate import Check, build_checks, run_checks


class TestQualityGate(unittest.TestCase):
    def test_build_checks_contains_every_required_gate_in_order(self):
        checks = build_checks("python")
        self.assertEqual(
            [c.name for c in checks],
            ["ruff", "format", "mypy", "registry", "unittest", "browser", "pytest"],
        )
        self.assertIn(
            "error::ResourceWarning", next(c for c in checks if c.name == "unittest").argv
        )

    def test_browser_suite_runs_in_its_own_process_and_is_skipped_in_discover(self):
        checks = {c.name: c for c in build_checks("python")}
        self.assertIn(("RZ_SKIP_BROWSER_SUITE", "1"), checks["unittest"].env)
        self.assertIn("tests.test_guscio_browser", checks["browser"].argv)
        self.assertIsNone(checks["browser"].env)

    def test_first_failure_is_returned(self):
        runner = mock.Mock(
            side_effect=[
                mock.Mock(returncode=0),
                mock.Mock(returncode=7),
            ]
        )
        checks = (
            Check("one", ("python", "-c", "pass")),
            Check("two", ("python", "-c", "raise SystemExit(7)")),
        )
        self.assertEqual(run_checks(checks, runner=runner), 7)
        self.assertEqual(runner.call_count, 2)

    def test_empty_gate_is_successful(self):
        self.assertEqual(run_checks((), runner=mock.Mock()), 0)
