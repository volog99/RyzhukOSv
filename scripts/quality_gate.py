from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

# Exit code returned when a check is aborted for exceeding its timeout
# (same value as coreutils `timeout`).
EXIT_TIMEOUT = 124


@dataclass(frozen=True)
class Check:
    name: str
    argv: tuple[str, ...]
    # Variabili d'ambiente in piu' per questo solo controllo (None = ambiente
    # invariato).
    env: tuple[tuple[str, str], ...] | None = None
    # Wall-clock limit in seconds (None = no limit).
    timeout: float | None = None
    # File where the check itself may leave diagnostics if it hangs (shown on
    # timeout).
    stack_file: str | None = None


# La suite nel browser gira in un processo tutto suo: dentro `unittest discover`
# condivideva il processo con gli altri ~2300 test (thread di sfondo, server e
# provider finti lasciati vivi) e sotto quel carico falliva a caso per tempo
# scaduto, ogni volta su un test diverso, mentre da sola passa sempre.
#
# Blocco osservato (T-045b): sul PC Windows del proprietario il controllo si e'
# fermato per minuti (CPU del processo a zero dopo una riga ERROR) in 3
# esecuzioni su 5, mentre a mano la stessa suite passa sempre. La CAUSA NON E'
# PROVATA e non si riproduce a comando. Per questo il controllo ha un timeout
# (mai appeso) e gira tramite `scripts.run_browser_suite`, che scrive gli stack
# di tutti i thread se la suite supera BROWSER_DUMP_AFTER secondi: al prossimo
# blocco il file indicato dal messaggio di TIMEOUT contiene le prove.
BROWSER_SUITE = "tests.test_guscio_browser"
SKIP_BROWSER_ENV = "RZ_SKIP_BROWSER_SUITE"
BROWSER_TIMEOUT = 900.0  # la suite dura ~350 s
BROWSER_DUMP_AFTER = 600.0
HANG_DUMP_DIR = Path("data") / "quality"  # `data/` e' ignorata da git


def kill_process_tree(process: subprocess.Popen) -> None:
    """Kill `process` and all its descendants (e.g. headless chrome)."""
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(process.pid)],
            check=False,
            capture_output=True,
        )
    else:
        try:
            # child leads its own session/group
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        process.kill()
    except OSError:
        pass
    process.wait()


def run_tree(argv, check=False, env=None, timeout=None):
    """`subprocess.run` look-alike that, on timeout, kills the whole process tree."""
    kwargs: dict = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    process = subprocess.Popen(argv, env=env, **kwargs)
    try:
        process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_process_tree(process)
        raise
    except BaseException:
        kill_process_tree(process)
        raise
    return subprocess.CompletedProcess(argv, process.returncode)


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


def baseline_runner(kind: str, python: str) -> tuple[str, ...]:
    """Prefisso che fa girare il comando dentro `scripts.test_baseline`: i test
    rossi noti stanno in `scripts/tests_baseline.txt` (motivo, tappa, scadenza);
    un rosso nuovo o un test della lista tornato verde fa fallire il controllo."""
    return (python, "-m", "scripts.test_baseline", "--kind", kind, "--")


def build_checks(python: str = sys.executable) -> tuple[Check, ...]:
    stack_file = (HANG_DUMP_DIR / time.strftime("browser-hang-%Y%m%d-%H%M%S.txt")).as_posix()
    return (
        Check("ruff", (python, "-m", "ruff", "check", "ryzhuk_os", "scripts", "tests")),
        Check(
            "format",
            (
                python,
                "-m",
                "ruff",
                "format",
                "--check",
                "ryzhuk_os",
                "scripts",
                "tests",
            ),
        ),
        Check("mypy", (python, "-m", "scripts.mypy_baseline")),
        Check(
            "registry",
            (python, "-m", "scripts.verify_contract_registry"),
        ),
        Check(
            "unittest",
            # Gli stessi test di `unittest discover -s tests -v`, divisi in piu' processi (PV1): il totale eseguito
            # deve restare quello della scoperta e un processo morto fa rosso (vedi scripts/unittest_shards.py).
            (
                *baseline_runner("unittest", python),
                python,
                "-m",
                "scripts.unittest_shards",
                "--start",
                "tests",
                "-W",
                "error::ResourceWarning",
            ),
            env=((SKIP_BROWSER_ENV, "1"),),
        ),
        Check(
            "browser",
            (
                python,
                "-W",
                "error::ResourceWarning",
                "-m",
                "scripts.run_browser_suite",
                "--suite",
                BROWSER_SUITE,
                "--dump-file",
                stack_file,
                "--dump-after",
                str(BROWSER_DUMP_AFTER),
            ),
            timeout=BROWSER_TIMEOUT,
            stack_file=stack_file,
        ),
        Check(
            "pytest",
            # -p no:unittest: le classi TestCase le esegue gia' unittest discover.
            (
                *baseline_runner("pytest", python),
                python,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:unittest",
                *pytest_function_files(),
            ),
        ),
    )


def run_checks(checks: Sequence[Check], runner: Callable = run_tree) -> int:
    for check in checks:
        print("[quality] " + check.name + ": " + " ".join(check.argv), flush=True)
        env = None if check.env is None else {**os.environ, **dict(check.env)}
        kwargs = {} if check.timeout is None else {"timeout": check.timeout}
        try:
            result = runner(check.argv, check=False, env=env, **kwargs)
        except subprocess.TimeoutExpired:
            where = check.stack_file or "nessun file di stack disponibile"
            limit = "?" if check.timeout is None else f"{check.timeout:g}"
            print(
                f"[quality] {check.name}: TIMEOUT dopo {limit} s"
                f" — controllo interrotto, vedi {where}",
                file=sys.stderr,
                flush=True,
            )
            return EXIT_TIMEOUT
        if result.returncode:
            return int(result.returncode)
    return 0


def main(argv: list[str] | None = None) -> int:
    return run_checks(build_checks())


if __name__ == "__main__":
    raise SystemExit(main())
