import contextlib
import io
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

from scripts.quality_gate import (
    BROWSER_TIMEOUT,
    EXIT_TIMEOUT,
    Check,
    build_checks,
    run_checks,
    run_tree,
)
from scripts.run_browser_suite import run_suite


def _process_is_running(pid: int) -> bool:
    """True se il processo e' ancora in esecuzione, False se e' terminato.

    `os.kill(pid, 0)` non solleva per uno zombie: il processo e' finito ma il
    PID resta finche' nessuno lo raccoglie, e in un container PID 1 puo' non
    farlo (osservato: dopo il kill del gruppo il nipote resta in stato `Z`,
    quindi il solo `kill(0)` lo dichiarava vivo). Dove c'e' `/proc` si guarda
    lo stato reale; altrove resta `kill(0)`.
    """
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except OSError:
        return True
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


class TestQualityGate(unittest.TestCase):
    def test_build_checks_contains_every_required_gate_in_order(self):
        checks = build_checks("python")
        self.assertEqual(
            [c.name for c in checks],
            ["ruff", "format", "mypy", "registry", "unittest", "browser", "pytest"],
        )
        self.assertIn(
            "error::ResourceWarning",
            next(c for c in checks if c.name == "unittest").argv,
        )

    def test_unittest_runs_the_whole_discovery_in_shards_under_the_baseline(self):
        argv = next(c for c in build_checks("python") if c.name == "unittest").argv
        self.assertEqual(
            argv[:6], ("python", "-m", "scripts.test_baseline", "--kind", "unittest", "--")
        )
        self.assertIn("scripts.unittest_shards", argv)
        self.assertEqual(argv[argv.index("--start") + 1], "tests")
        self.assertEqual(argv[argv.index("-W") + 1], "error::ResourceWarning")

    def test_browser_suite_runs_in_its_own_process_and_is_skipped_in_discover(self):
        checks = {c.name: c for c in build_checks("python")}
        self.assertIn(("RZ_SKIP_BROWSER_SUITE", "1"), checks["unittest"].env)
        self.assertIn("tests.test_guscio_browser", checks["browser"].argv)
        self.assertIn("scripts.run_browser_suite", checks["browser"].argv)
        self.assertIsNone(checks["browser"].env)

    def test_first_failure_is_returned(self):
        runner = mock.Mock(
            side_effect=[
                mock.Mock(returncode=0),
                mock.Mock(returncode=7),
            ]
        )
        checks = (
            Check("one", ("python", "-c", "pass")),
            Check("two", ("python", "-c", "raise SystemExit(7)")),
        )
        self.assertEqual(run_checks(checks, runner=runner), 7)
        self.assertEqual(runner.call_count, 2)

    def test_empty_gate_is_successful(self):
        self.assertEqual(run_checks((), runner=mock.Mock()), 0)

    def test_only_browser_has_a_timeout(self):
        checks = {c.name: c for c in build_checks("python")}
        self.assertEqual(checks["browser"].timeout, BROWSER_TIMEOUT)
        self.assertEqual(BROWSER_TIMEOUT, 900.0)
        self.assertTrue(checks["browser"].stack_file)
        self.assertIn(checks["browser"].stack_file, checks["browser"].argv)
        for name, check in checks.items():
            if name != "browser":
                self.assertIsNone(check.timeout, name)

    def test_timeout_is_passed_to_runner_only_when_set(self):
        runner = mock.Mock(return_value=mock.Mock(returncode=0))
        run_checks((Check("a", ("x",)), Check("b", ("y",), timeout=5.0)), runner=runner)
        self.assertNotIn("timeout", runner.call_args_list[0].kwargs)
        self.assertEqual(runner.call_args_list[1].kwargs["timeout"], 5.0)

    def test_timeout_returns_124_with_clear_message(self):
        runner = mock.Mock(side_effect=subprocess.TimeoutExpired(("x",), 3))
        check = Check("browser", ("x",), timeout=3.0, stack_file="data/quality/s.txt")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = run_checks((check, Check("after", ("z",))), runner=runner)
        self.assertEqual(code, 124)
        self.assertEqual(EXIT_TIMEOUT, 124)
        self.assertEqual(runner.call_count, 1)
        self.assertIn("[quality] browser: TIMEOUT dopo 3 s", err.getvalue())
        self.assertIn("data/quality/s.txt", err.getvalue())

    def test_run_tree_returns_exit_code(self):
        result = run_tree((sys.executable, "-c", "raise SystemExit(3)"), timeout=60)
        self.assertEqual(result.returncode, 3)

    def test_run_tree_timeout_kills_descendants(self):
        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "grandchild.pid"
            code = textwrap.dedent(f"""
                import subprocess, sys, time
                p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
                open({str(pid_file)!r}, "w").write(str(p.pid))
                time.sleep(60)
                """)
            with self.assertRaises(subprocess.TimeoutExpired):
                run_tree((sys.executable, "-c", code), timeout=3)
            pid = int(pid_file.read_text())
            if sys.platform != "win32":
                deadline = time.monotonic() + 5
                alive = True
                while alive and time.monotonic() < deadline:
                    alive = _process_is_running(pid)
                    if alive:
                        time.sleep(0.1)
                self.assertFalse(alive, "grandchild survived the timeout")


class TestRunBrowserSuite(unittest.TestCase):
    def _run(self, body: str, dump_after: float):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "fake_suite_mod.py").write_text(
            "import time, unittest\n"
            "class T(unittest.TestCase):\n"
            "    def test_it(self):\n"
            f"        {body}\n",
            encoding="utf-8",
        )
        sys.path.insert(0, tmp.name)
        self.addCleanup(sys.path.remove, tmp.name)
        self.addCleanup(sys.modules.pop, "fake_suite_mod", None)
        dump = root / "sub" / "hang.txt"
        code = run_suite("fake_suite_mod", dump, dump_after, stream=io.StringIO())
        return code, dump

    def test_slow_suite_leaves_stack_dump(self):
        code, dump = self._run("time.sleep(2.5)", dump_after=1.0)
        self.assertEqual(code, 0)
        self.assertTrue(dump.exists())
        self.assertIn("most recent call first", dump.read_text(encoding="utf-8"))

    def test_fast_suite_leaves_no_file(self):
        code, dump = self._run("pass", dump_after=30.0)
        self.assertEqual(code, 0)
        self.assertFalse(dump.exists())

    def test_failing_suite_returns_1(self):
        code, dump = self._run("self.fail('x')", dump_after=30.0)
        self.assertEqual(code, 1)
        self.assertFalse(dump.exists())
