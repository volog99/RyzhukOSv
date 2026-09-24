"""Benchmark engine versionato, ripetibile e non distruttivo (Task 5).

Un benchmark è una funzione pura sul tempo di esecuzione: non scrive su disco,
non cambia configurazione, produce solo una misura ripetibile con la versione
del benchmark e un checksum dei parametri. Serve al Performance Governor per
confrontare prima/dopo senza effetti collaterali.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field


@dataclass
class BenchmarkRun:
    benchmark_id: str
    version: str
    name: str
    iterations: int
    median_ms: float
    p95_ms: float
    units: str = "ms"
    params_digest: str = ""
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    started_at: str = field(
        default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    )

    def to_dict(self) -> dict:
        return {
            "benchmarkId": self.benchmark_id,
            "version": self.version,
            "name": self.name,
            "iterations": self.iterations,
            "medianMs": self.median_ms,
            "p95Ms": self.p95_ms,
            "units": self.units,
            "paramsDigest": self.params_digest,
            "runId": self.run_id,
            "startedAt": self.started_at,
        }


def params_digest(params: dict) -> str:
    canonical = json.dumps(params, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _percentile(sorted_values: list[float], percentile: float) -> float:
    if not sorted_values:
        return 0.0
    values = sorted(sorted_values)
    index = int(round((percentile / 100.0) * (len(values) - 1)))
    return values[min(index, len(values) - 1)]


def run_benchmark(
    benchmark_id: str,
    version: str,
    name: str,
    function,
    *,
    iterations: int = 10,
    params: dict | None = None,
) -> BenchmarkRun:
    """Esegue ``function`` più volte e restituisce le statistiche versionali."""
    samples: list[float] = []
    for _ in range(max(1, iterations)):
        started = time.perf_counter()
        function()
        samples.append((time.perf_counter() - started) * 1000.0)
    sorted_samples = sorted(samples)
    median = sorted_samples[len(sorted_samples) // 2] if sorted_samples else 0.0
    return BenchmarkRun(
        benchmark_id=benchmark_id,
        version=version,
        name=name,
        iterations=len(samples),
        median_ms=round(median, 3),
        p95_ms=round(_percentile(sorted_samples, 95), 3),
        params_digest=params_digest(params or {}),
    )


@dataclass
class BenchmarkSuite:
    """Raccolta di benchmark confrontabili e versionati."""

    def __init__(self):
        self._results: list[BenchmarkRun] = []

    def run(self, *specs) -> dict:
        """Ogni spec è un dict con benchmarkId/version/name/function/params."""
        self._results = []
        for spec in specs:
            result = run_benchmark(
                spec["benchmarkId"],
                spec["version"],
                spec["name"],
                spec["function"],
                iterations=int(spec.get("iterations", 10)),
                params=spec.get("params") or {},
            )
            self._results.append(result)
        return self.summary()

    def summary(self) -> dict:
        return {
            "results": [r.to_dict() for r in self._results],
            "passed": bool(self._results),
        }
