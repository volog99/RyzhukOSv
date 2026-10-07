"""Benchmark engine (Task 5) — test separati per una lettura chiara."""

from __future__ import annotations

import unittest

from ryzhuk_os.performance.benchmarks import BenchmarkRun, run_benchmark


class TestBenchmarkRunSerialization(unittest.TestCase):
    def test_to_dict_carries_identity_fields(self):
        run = BenchmarkRun(
            benchmark_id="b",
            version="1.0",
            name="n",
            iterations=1,
            median_ms=1.0,
            p95_ms=1.0,
        )
        data = run.to_dict()
        for key in (
            "benchmarkId",
            "version",
            "name",
            "iterations",
            "medianMs",
            "p95Ms",
        ):
            self.assertIn(key, data)

    def test_run_id_is_unique(self):
        a = run_benchmark("x", "1.0", "n", lambda: None, iterations=1)
        b = run_benchmark("x", "1.0", "n", lambda: None, iterations=1)
        self.assertNotEqual(a.run_id, b.run_id)


if __name__ == "__main__":
    unittest.main()
