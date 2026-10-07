from __future__ import annotations

import argparse
import json
import platform
import tempfile
import time
from pathlib import Path

from ryzhuk_os.store import Store

LIMITS_MS = {"storeOpenP95Ms": 2_000.0, "messageRoundTripP95Ms": 500.0}


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(len(ordered) * 0.95) - 1))
    return round(ordered[index], 3)


def measure(iterations: int, root: Path) -> dict:
    opens, turns = [], []
    failures = 0
    for index in range(iterations):
        started = time.perf_counter()
        try:
            with Store(root / f"bench-{index}.sqlite3") as store:
                opens.append((time.perf_counter() - started) * 1_000)
                turn = time.perf_counter()
                store.add_message("agent:bench", "user", "Benchmark", "ping")
                if store.messages("agent:bench")[-1]["text"] != "ping":
                    failures += 1
                turns.append((time.perf_counter() - turn) * 1_000)
        except Exception:
            failures += 1
    return {
        "schemaVersion": "1.0",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "iterations": iterations,
        "storeOpenP95Ms": _p95(opens),
        "messageRoundTripP95Ms": _p95(turns),
        "failures": failures,
    }


def assert_thresholds(report: dict) -> None:
    if report.get("failures"):
        raise RuntimeError("benchmark failures: " + str(report["failures"]))
    for name, limit in LIMITS_MS.items():
        value = float(report[name])
        if value > limit:
            raise RuntimeError(name + "=" + str(value) + " exceeds " + str(limit))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--iterations", type=int, default=25)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = measure(
        max(5, args.iterations), Path(tempfile.mkdtemp(prefix="ryzhukos-benchmark-"))
    )
    assert_thresholds(report)
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
