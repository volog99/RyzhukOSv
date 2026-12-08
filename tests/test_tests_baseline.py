from __future__ import annotations

import datetime as dt
import unittest

from scripts import test_baseline as tb
from scripts.quality_gate import build_checks

TODAY = dt.date(2026, 12, 8)
TEXT = (
    "unittest | test_a.A.test_x | all | motivo | tappa uno | 2027-01-31\n"
    "pytest | tests/test_b.py::test_y | windows | solo Windows | tappa due | 2027-01-31\n"
)
ENTRIES = tb.parse_baseline(TEXT)


class TestsBaselineTest(unittest.TestCase):
    def test_new_red_test_fails(self):
        problems = tb.evaluate(
            "unittest", {"test_a.A.test_x", "test_c.C.test_z"}, ENTRIES, "linux", TODAY
        )
        self.assertEqual(len(problems), 1)
        self.assertIn("test_c.C.test_z", problems[0])

    def test_listed_test_turned_green_fails(self):
        problems = tb.evaluate("unittest", set(), ENTRIES, "linux", TODAY)
        self.assertEqual(len(problems), 1)
        self.assertIn("test_a.A.test_x", problems[0])

    def test_known_reds_pass(self):
        self.assertEqual(tb.evaluate("unittest", {"test_a.A.test_x"}, ENTRIES, "linux", TODAY), [])

    def test_windows_only_entry_is_not_required_elsewhere(self):
        self.assertEqual(tb.evaluate("pytest", set(), ENTRIES, "linux", TODAY), [])
        self.assertEqual(
            tb.evaluate("pytest", {"tests/test_b.py::test_y"}, ENTRIES, "windows", TODAY), []
        )
        self.assertTrue(tb.evaluate("pytest", {"tests/test_b.py::test_y"}, ENTRIES, "linux", TODAY))

    def test_expired_entry_fails(self):
        problems = tb.evaluate(
            "unittest", {"test_a.A.test_x"}, ENTRIES, "linux", dt.date(2027, 2, 1)
        )
        self.assertTrue(any("scaduta" in p for p in problems))

    def test_unittest_ids_are_normalised_across_python_versions(self):
        old = "FAIL: test_x (test_a.A)\n"
        new = "ERROR: test_x (test_a.A.test_x)\nnoise\n"
        self.assertEqual(tb.failed_tests("unittest", old), {"test_a.A.test_x"})
        self.assertEqual(tb.failed_tests("unittest", new), {"test_a.A.test_x"})

    def test_pytest_ids(self):
        out = "FAILED tests/t.py::test_a - assert 1\nERROR tests/u.py::test_b\nx\n"
        self.assertEqual(
            tb.failed_tests("pytest", out), {"tests/t.py::test_a", "tests/u.py::test_b"}
        )

    def test_malformed_baseline_rejected(self):
        with self.assertRaises(ValueError):
            tb.parse_baseline("pytest | solo | due campi")

    def test_committed_baseline_is_valid_and_complete(self):
        entries = tb.parse_baseline(tb.BASELINE.read_text(encoding="utf-8"))
        self.assertTrue(entries)
        for entry in entries:
            self.assertEqual(entry.expires, dt.date(2027, 1, 31))

    def test_gate_runs_unittest_and_pytest_through_the_baseline(self):
        checks = {c.name: c for c in build_checks("python")}
        for name in ("unittest", "pytest"):
            self.assertIn("scripts.test_baseline", checks[name].argv)


if __name__ == "__main__":
    unittest.main()
