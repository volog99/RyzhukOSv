from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence


@dataclass(frozen=True)
class Check:
    name: str
    argv: tuple[str, ...]


def pytest_function_files(root: str | Path = "tests") -> tuple[str, ...]:
    """I file di test con funzioni `def test_` a livello di modulo: `unittest
    discover` raccoglie solo le classi TestCase, quindi queste funzioni vanno
    fatte girare da pytest - tutte, scoperte da sole, cosi' un file nuovo non
    resta mai fuori dal gate (PR-014: tests/test_vault_key.py e 9 test di
    tests/test_division_bundle.py non giravano)."""
    found = []
    for path in sorted(Path(root).rglob("test_*.py")):
        if re.search(r"^def test_", path.read_text(encoding="utf-8"), re.MULTILINE):
            found.append(path.as_posix())
    return tuple(found)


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
            # -p no:unittest: le classi TestCase le esegue gia' unittest discover.
            (python, "-m", "pytest", "-q", "-p", "no:unittest", *pytest_function_files()),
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
