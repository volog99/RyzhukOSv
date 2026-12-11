"""Prove di scripts/unittest_shards.py: la suite divisa in piu' processi esegue gli stessi test di `discover`.

Le prove end-to-end girano su una cartella di test finta e minuscola (mai sulla suite vera): un import rotto, un
test rosso e un processo che muore devono dare rosso, e gli id dei rossi devono essere quelli che legge
`scripts.test_baseline`.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from scripts import test_baseline as tb
from scripts import unittest_shards as us

ROOT = Path(__file__).resolve().parents[1]

CLASSES = """
import unittest

class A(unittest.TestCase):
    def test_1(self):
        pass

    def test_2(self):
        pass

class B(unittest.TestCase):
    calls = 0

    @classmethod
    def setUpClass(cls):
        B.calls += 1

    def test_1(self):
        self.assertEqual(B.calls, 1)

    def test_2(self):
        self.assertEqual(B.calls, 1)

    @unittest.skip("saltato di proposito")
    def test_3(self):
        pass
"""

MORE = """
import unittest

class C(unittest.TestCase):
    def test_1(self):
        pass

class D(unittest.TestCase):
    def test_1(self):
        pass
"""


class PartitionTest(unittest.TestCase):
    def test_round_robin_keeps_every_group_once(self):
        groups = [["a1", "a2"], ["b1"], ["c1"], ["d1", "d2", "d3"], ["e1"]]
        buckets = us.partition(groups, 2)
        self.assertEqual(buckets, [["a1", "a2", "c1", "e1"], ["b1", "d1", "d2", "d3"]])
        flat = [t for b in buckets for t in b]
        self.assertEqual(sorted(flat), sorted(t for g in groups for t in g))

    def test_more_shards_than_groups_leaves_empty_buckets(self):
        self.assertEqual(us.partition([["a"]], 3), [["a"], [], []])

    def test_empty_input(self):
        self.assertEqual(us.partition([], 2), [[], []])

    def test_shards_must_be_positive(self):
        with self.assertRaises(ValueError):
            us.partition([["a"]], 0)

    def test_groups_are_contiguous_runs_of_the_same_class(self):
        class X(unittest.TestCase):
            def test_a(self):
                pass

            def test_b(self):
                pass

        class Y(unittest.TestCase):
            def test_a(self):
                pass

        tests = [X("test_a"), X("test_b"), Y("test_a"), X("test_a")]
        groups = us.group_contiguous(tests)
        self.assertEqual([len(g) for g in groups], [2, 1, 1])


class VerifyTest(unittest.TestCase):
    def report(self, discovered=5, assigned=2, ran=2):
        return {"discovered": discovered, "assigned": assigned, "ran": ran}

    def test_regular_shards_have_no_problems(self):
        reports = [self.report(), self.report(assigned=3, ran=3)]
        self.assertEqual(us.verify(reports, [0, 1]), [])

    def test_dead_process_without_report_is_a_problem(self):
        problems = us.verify([self.report(), None], [0, -9])
        self.assertTrue(any("codice -9" in p for p in problems))
        self.assertTrue(any("resoconto" in p for p in problems))

    def test_timeout_is_a_problem(self):
        problems = us.verify([self.report(), self.report(assigned=3, ran=3)], [0, None])
        self.assertTrue(any("tempo massimo" in p for p in problems))

    def test_total_must_match_discovery(self):
        problems = us.verify([self.report(), self.report(assigned=2, ran=2)], [0, 0])
        self.assertTrue(any("4" in p and "5" in p for p in problems))

    def test_shards_must_agree_on_discovery(self):
        problems = us.verify([self.report(), self.report(discovered=6, assigned=3, ran=3)], [0, 0])
        self.assertTrue(any("disaccordo" in p for p in problems))

    def test_ran_must_match_assigned(self):
        problems = us.verify([self.report(), self.report(assigned=3, ran=2)], [0, 0])
        self.assertTrue(any("eseguiti 2 su 3" in p for p in problems))

    def test_no_tests_discovered_is_a_problem(self):
        problems = us.verify([self.report(0, 0, 0)], [0])
        self.assertTrue(any("nessun test" in p for p in problems))

    def test_empty_shard_list_is_a_problem(self):
        self.assertTrue(us.verify([], []))

    def test_shards_must_match_the_serial_count(self):
        reports = [self.report(), self.report(assigned=3, ran=3)]
        self.assertEqual(us.verify(reports, [0, 0], expected=5), [])
        problems = us.verify(reports, [0, 0], expected=6)
        self.assertTrue(any("conteggio" in p and "6" in p for p in problems))


class ShardsEndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="shards-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.write("test_classes.py", CLASSES)
        self.write("test_more.py", MORE)

    def write(self, name: str, body: str) -> None:
        (self.tmp / name).write_text(textwrap.dedent(body), encoding="utf-8")

    def run_shards(
        self,
        shards: int = 2,
        baseline: bool = False,
        root: Path | None = None,
        start: Path | None = None,
    ) -> subprocess.CompletedProcess:
        command = [
            sys.executable,
            "-m",
            "scripts.unittest_shards",
            *(["--root", str(root)] if root is not None else []),
            "--start",
            str(start or self.tmp),
            "--shards",
            str(shards),
            "-W",
            "error::ResourceWarning",
        ]
        if baseline:
            command = [
                sys.executable,
                "-m",
                "scripts.test_baseline",
                "--kind",
                "unittest",
                "--",
                *command,
            ]
        return subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )

    def test_import_side_effects_run_once_before_the_shards(self):
        # Come `server.py` con `Store()`: all'import una migrazione non idempotente su un database comune. Se i
        # processi importano insieme, uno trova la colonna già aggiunta e il modulo diventa un errore di import.
        db = (self.tmp / "comune.sqlite3").as_posix()
        self.write(
            "test_migra.py",
            f"""
            import sqlite3, time, unittest

            con = sqlite3.connect({db!r}, timeout=30)
            con.execute("CREATE TABLE IF NOT EXISTS t (a)")
            con.commit()
            cols = [r[1] for r in con.execute("PRAGMA table_info(t)")]
            time.sleep(0.5)
            if "b" not in cols:
                con.execute("ALTER TABLE t ADD COLUMN b")
                con.commit()
            con.close()

            class M(unittest.TestCase):
                def test_ok(self):
                    pass
            """,
        )
        done = self.run_shards(shards=4)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("eseguiti 8 test su 8 scoperti in 4 processi", done.stdout)

    def test_each_shard_runs_in_its_own_copy_without_the_data_folder(self):
        # Come `ryzhuk_os/`: i moduli scrivono in `<radice>/data/` (percorso fisso). Ogni shard ha la sua copia
        # della radice, senza `data/`, cosi' due processi non scrivono mai nello stesso file.
        root = self.tmp / "radice"
        (root / "data").mkdir(parents=True)
        (root / "data" / "vero.txt").write_text("dati veri", encoding="utf-8")
        (root / "tests").mkdir()
        body = f"""
            import os, unittest
            from pathlib import Path

            HERE = Path(__file__).resolve().parents[1]

            class {{name}}(unittest.TestCase):
                def test_own_root(self):
                    self.assertNotEqual(HERE, Path({root.resolve().as_posix()!r}))
                    self.assertFalse((HERE / "data").exists())
                    self.assertTrue((HERE.parent / "vicino").is_dir() or os.name == "nt")
                    (HERE / "data").mkdir()
                    (HERE / "data" / "scritto.txt").write_text("{{name}}", encoding="utf-8")
            """
        for name in ("A", "B"):
            text = textwrap.dedent(body).replace("{name}", name)
            (root / "tests" / f"test_{name.lower()}.py").write_text(text, encoding="utf-8")
        (self.tmp / "vicino").mkdir()
        done = self.run_shards(shards=2, root=root, start=root / "tests")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("eseguiti 2 test su 2 scoperti in 2 processi", done.stdout)
        self.assertEqual(sorted(p.name for p in (root / "data").iterdir()), ["vero.txt"])

    def test_copy_keeps_code_and_git_but_not_data_or_caches(self):
        root = self.tmp / "radice"
        for rel in (
            "pkg/a.py",
            ".git/HEAD",
            "data/x.db",
            "pkg/__pycache__/a.pyc",
            "tests/data/fixture.json",
        ):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text("x", encoding="utf-8")
        copy = us.copy_root(root, self.tmp / "copia")
        found = sorted(p.relative_to(copy).as_posix() for p in copy.rglob("*") if p.is_file())
        self.assertEqual(found, [".git/HEAD", "pkg/a.py", "tests/data/fixture.json"])

    def test_copy_warns_when_the_link_to_the_site_is_refused(self):
        root = self.tmp / "radice"
        root.mkdir()
        (self.tmp / "ryzhukai.net").mkdir()
        said: list[str] = []
        with (
            mock.patch.object(Path, "symlink_to", side_effect=OSError),
            mock.patch.object(us, "_say", said.append),
        ):
            us.copy_root(root, self.tmp / "copia" / "radice")
        self.assertEqual(len(said), 1, said)
        self.assertIn("[shards]", said[0])
        self.assertIn("ryzhukai.net", said[0])

    def discover_count(self) -> int:
        return unittest.TestLoader().discover(str(self.tmp)).countTestCases()

    def test_green_suite_runs_every_discovered_test(self):
        done = self.run_shards(shards=3)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        total = self.discover_count()
        self.assertEqual(total, 7)
        self.assertIn(f"eseguiti {total} test su {total} scoperti in 3 processi", done.stdout)

    def test_red_test_keeps_the_discover_id_read_by_the_baseline(self):
        self.write(
            "test_red.py",
            "import unittest\n\nclass R(unittest.TestCase):\n    def test_no(self):\n        self.fail('rosso')\n",
        )
        done = self.run_shards()
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertEqual(tb.failed_tests("unittest", done.stdout), {"test_red.R.test_no"})

    def test_skip_in_setupclass_or_setupmodule_is_not_a_dead_shard(self):
        # I test di una classe o di un modulo saltati in setUpClass/setUpModule non passano da startTest (non
        # contano in testsRun) ma sono stati gestiti: niente uscita 3, come con `unittest discover`.
        self.write(
            "test_skip_class.py",
            """
            import unittest

            class S(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    raise unittest.SkipTest("manca il browser")

                def test_a(self):
                    pass

                def test_b(self):
                    pass
            """,
        )
        self.write(
            "test_skip_module.py",
            """
            import unittest

            def setUpModule():
                raise unittest.SkipTest("manca il servizio")

            class M(unittest.TestCase):
                def test_c(self):
                    pass
            """,
        )
        done = self.run_shards(shards=3)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("eseguiti 10 test su 10 scoperti in 3 processi", done.stdout)

    def test_error_in_setupclass_is_red_but_not_irregular(self):
        self.write(
            "test_setup_error.py",
            """
            import unittest

            class E(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    raise RuntimeError("preparazione rotta")

                def test_a(self):
                    pass
            """,
        )
        done = self.run_shards()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)

    def test_import_error_is_red(self):
        self.write("test_broken.py", "import modulo_che_non_esiste\n")
        done = self.run_shards()
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertEqual(
            tb.failed_tests("unittest", done.stdout), {"unittest.loader._FailedTest.test_broken"}
        )

    def test_dead_process_is_red_even_without_failed_tests(self):
        self.write(
            "test_dies.py",
            "import os, unittest\n\nclass Z(unittest.TestCase):\n    def test_dies(self):\n        os._exit(7)\n",
        )
        done = self.run_shards()
        self.assertEqual(done.returncode, us.EXIT_IRREGULAR, done.stdout)
        self.assertIn("codice 7", done.stdout)

    def test_baseline_wrapper_turns_a_dead_process_red(self):
        self.write(
            "test_dies.py",
            "import os, unittest\n\nclass Z(unittest.TestCase):\n    def test_dies(self):\n        os._exit(7)\n",
        )
        done = self.run_shards(baseline=True)
        self.assertNotEqual(done.returncode, 0, done.stdout)

    def test_baseline_wrapper_accepts_a_green_sharded_suite(self):
        done = self.run_shards(baseline=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("test_baseline[unittest]: ok", done.stdout)

    def test_empty_folder_is_red_not_a_crash(self):
        empty = self.tmp / "vuota"
        empty.mkdir()
        done = subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.unittest_shards",
                "--start",
                str(empty),
                "--shards",
                "2",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        self.assertEqual(done.returncode, us.EXIT_IRREGULAR, done.stdout + done.stderr)
        self.assertIn("nessun test", done.stdout)
        self.assertNotIn("Traceback", done.stdout + done.stderr)


class DefaultShardsTest(unittest.TestCase):
    def test_env_override_and_fallback(self):
        from unittest import mock

        with mock.patch.dict("os.environ", {us.SHARDS_ENV: "3"}):
            self.assertEqual(us.default_shards(), 3)
        for bad in ("", "0", "x"):
            with mock.patch.dict("os.environ", {us.SHARDS_ENV: bad}):
                self.assertGreaterEqual(us.default_shards(), 1)


if __name__ == "__main__":
    unittest.main()
