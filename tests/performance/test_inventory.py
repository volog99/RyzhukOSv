"""Inventario hardware e benchmark versionati (Task 5)."""

from __future__ import annotations

import unittest
from unittest import mock

from ryzhuk_os.performance.benchmarks import (
    BenchmarkRun,
    BenchmarkSuite,
    params_digest,
    run_benchmark,
)
from ryzhuk_os.performance.inventory import HardwareInventory, collect_inventory


class TestInventoryUnknownNotZero(unittest.TestCase):
    def test_missing_gpu_is_unknown_not_zero(self):
        inv = collect_inventory(gpu_reader=lambda: ("unknown", None))
        self.assertEqual(inv.gpu_model, "unknown")
        self.assertIsNone(inv.vram_gb)

    def test_missing_thermal_is_none(self):
        inv = collect_inventory(gpu_reader=lambda: ("unknown", None))
        self.assertIsNone(inv.thermals_c)

    def test_injected_gpu_is_kept(self):
        inv = collect_inventory(gpu_reader=lambda: ("RTX 5060", 8))
        self.assertEqual(inv.gpu_model, "RTX 5060")
        self.assertEqual(inv.vram_gb, 8)

    def test_to_dict_rounds_unknown(self):
        inv = HardwareInventory(gpu_model="unknown", vram_gb=None)
        data = inv.to_dict()
        self.assertIsNone(data["vramGb"])
        self.assertEqual(data["gpuModel"], "unknown")


class TestBenchmarks(unittest.TestCase):
    def test_run_is_repeatable_and_versioned(self):
        result = run_benchmark(
            "bench-cpu", "1.0", "somma", lambda: sum(range(100)), iterations=3
        )
        self.assertEqual(result.benchmark_id, "bench-cpu")
        self.assertEqual(result.version, "1.0")
        self.assertEqual(result.iterations, 3)
        self.assertGreaterEqual(result.median_ms, 0.0)
        self.assertGreaterEqual(result.p95_ms, 0.0)

    def test_different_versions_are_distinct(self):
        a = run_benchmark("x", "1.0", "n", lambda: None, iterations=2)
        b = run_benchmark("x", "2.0", "n", lambda: None, iterations=2)
        self.assertNotEqual(a.version, b.version)

    def test_params_digest_is_deterministic_and_order_independent(self):
        self.assertEqual(
            params_digest({"a": 1, "b": 2}), params_digest({"b": 2, "a": 1})
        )
        self.assertNotEqual(params_digest({"a": 1}), params_digest({"a": 2}))

    def test_suite_runs_multiple_benchmarks(self):
        suite = BenchmarkSuite()
        summary = suite.run(
            {
                "benchmarkId": "b1",
                "version": "1.0",
                "name": "n1",
                "function": lambda: None,
                "iterations": 2,
            },
            {
                "benchmarkId": "b2",
                "version": "1.0",
                "name": "n2",
                "function": lambda: None,
                "iterations": 2,
            },
        )
        self.assertTrue(summary["passed"])
        self.assertEqual(len(summary["results"]), 2)

    def test_benchmark_is_non_destructive(self):
        # Il benchmark non deve toccare il filesystem: esegue solo la funzione.
        with mock.patch("builtins.open") as fake_open:
            run_benchmark("x", "1.0", "n", lambda: None, iterations=1)
        fake_open.assert_not_called()


if __name__ == "__main__":
    unittest.main()
