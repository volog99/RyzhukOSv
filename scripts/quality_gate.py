from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from typing import Callable, Sequence


@dataclass(frozen=True)
class Check:
    name: str
    argv: tuple[str, ...]


def build_checks(python: str = sys.executable) -> tuple[Check, ...]:
    return (
        Check("ruff", (python, "-m", "ruff", "check", "ryzhuk_os", "scripts", "tests")),
        Check(
            "format", (python, "-m", "ruff", "format", "--check", "ryzhuk_os", "scripts", "tests")
        ),
        Check("mypy", (python, "-m", "mypy", "ryzhuk_os", "scripts")),
        Check(
            "registry",
            (python, "-m", "scripts.verify_contract_registry"),
        ),
        Check(
            "unittest",
            (
                python,
                "-W",
                "error::ResourceWarning",
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-v",
            ),
        ),
        Check(
            "pytest",
            (
                python,
                "-m",
                "pytest",
                "-q",
                "tests/model_lab/test_model_lab.py",
                "tests/project_intelligence/test_project_intelligence.py",
                "tests/remote_agency/test_remote_agency.py",
                "tests/test_vault_key.py",
            ),
        ),
    )


def run_checks(checks: Sequence[Check], runner: Callable = subprocess.run) -> int:
    for check in checks:
        print("[quality] " + check.name + ": " + " ".join(check.argv), flush=True)
        result = runner(check.argv, check=False)
        if result.returncode:
            return int(result.returncode)
    return 0


def main(argv: list[str] | None = None) -> int:
    return run_checks(build_checks())


if __name__ == "__main__":
    raise SystemExit(main())
