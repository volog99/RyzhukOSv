import tempfile
import unittest
from pathlib import Path

from scripts.benchmark_baseline import assert_thresholds, measure


class TestBenchmarkBaseline(unittest.TestCase):
    def test_report_has_stable_schema(self):
        report = measure(5, Path(tempfile.mkdtemp()))
        self.assertEqual(report["schemaVersion"], "1.0")
        self.assertEqual(report["iterations"], 5)
        self.assertGreaterEqual(report["storeOpenP95Ms"], 0)
        self.assertGreaterEqual(report["messageRoundTripP95Ms"], 0)
        self.assertEqual(report["failures"], 0)

    def test_impossible_latency_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "storeOpenP95Ms"):
            assert_thresholds(
                {
                    "storeOpenP95Ms": 10_001,
                    "messageRoundTripP95Ms": 1,
                    "failures": 0,
                }
            )
