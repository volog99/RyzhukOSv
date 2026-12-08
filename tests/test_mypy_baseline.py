from __future__ import annotations

import datetime as dt
import unittest

from scripts import mypy_baseline as mb

TODAY = dt.date(2026, 12, 8)
BASE = mb.parse_baseline("a/old.py | motivo | 2027-01-31\n# commento\n")
OUT = "a\\old.py:3: error: x  [attr-defined]\nnew.py:1:2: error: y  [misc]\nnote line\n"


class MypyBaselineTest(unittest.TestCase):
    def test_error_outside_baseline_fails(self):
        problems = mb.evaluate(mb.error_files(OUT), BASE, TODAY)
        self.assertEqual(len(problems), 1)
        self.assertIn("new.py", problems[0])

    def test_clean_baselined_file_fails(self):
        problems = mb.evaluate({}, BASE, TODAY)
        self.assertEqual(len(problems), 1)
        self.assertIn("a/old.py", problems[0])

    def test_only_known_errors_pass(self):
        self.assertEqual(mb.evaluate({"a/old.py": 2}, BASE, TODAY), [])

    def test_expired_entry_fails(self):
        problems = mb.evaluate({"a/old.py": 1}, BASE, dt.date(2027, 2, 1))
        self.assertTrue(any("scaduta" in p for p in problems))

    def test_malformed_baseline_rejected(self):
        with self.assertRaises(ValueError):
            mb.parse_baseline("file | senza scadenza")

    def test_committed_baseline_is_valid(self):
        entries = mb.parse_baseline(mb.BASELINE.read_text(encoding="utf-8"))
        self.assertIn("ryzhuk_os/local_simulation_runtime.py", entries)


if __name__ == "__main__":
    unittest.main()
