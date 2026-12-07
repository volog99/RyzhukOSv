"""Gate F1 locale/offline: non chiama GitHub Actions o servizi esterni."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKS = (
    ("native-core", ("test_native_edit.py",)),
    ("operator-and-mission", ("test_native_edit_routes.py",)),
    ("selfedit-collision", ("test_selfedit_native_collision.py",)),
    ("legacy-ui-sha", ("test_files_sha_conflict.py",)),
    ("legacy-selfedit", ("test_ryzhuk_os.py", "TestSelfEdit")),
)


def main() -> int:
    results: list[dict] = []
    for name, params in CHECKS:
        args = [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-p",
            params[0],
            "-v",
        ]
        if name == "legacy-ui-sha":
            args = [sys.executable, "-m", "pytest", "-q", "tests/" + params[0]]
        elif len(params) > 1:
            args.extend(("-k", params[1]))
        started = time.monotonic()
        try:
            completed = subprocess.run(
                args,
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )
            passed = completed.returncode == 0
            log = (completed.stdout + completed.stderr)[-15000:]
        except subprocess.TimeoutExpired as error:
            passed = False
            log = "Timeout: " + str(error)
        results.append(
            {
                "name": name,
                "passed": passed,
                "duration_seconds": round(time.monotonic() - started, 3),
                "command": args[1:],
                "log": log,
            }
        )
        print(("[OK] " if passed else "[FAIL] ") + name, flush=True)

    report = {
        "mode": "offline, no GitHub Actions",
        "python": sys.version.split()[0],
        "checks": results,
        "passed": all(row["passed"] for row in results),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
