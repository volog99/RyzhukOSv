"""Prova di comportamento di scripts/unisci-tappa.sh su un repository vero in una cartella temporanea.

`gh` e' finto (sta in un PATH di prova); git e' quello vero, con un `origin` bare. Si controlla cosa lo script
tocca e, soprattutto, cosa NON tocca: file non tracciati, commit non spinti, altri branch gia' uniti, il checkout
principale quando non e' su main.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "unisci-tappa.sh"
BASH = shutil.which("bash")

FAKE_GH = """#!/usr/bin/env bash
case "$*" in
  *"--json state "*) echo "$FAKE_STATE" ;;
  *headRefOid*) echo "$FAKE_SHA" ;;
  *headRefName*) echo "$FAKE_HEAD" ;;
  *isCrossRepository*) echo "${FAKE_CROSS:-false}" ;;
  *statusCheckRollup*) cat "$FAKE_ROLLUP" ;;
  "pr merge"*) echo merge >> "$FAKE_LOG" ;;
  *) echo "gh finto: comando non previsto: $*" >&2; exit 1 ;;
esac
"""


def _p(path: Path) -> str:
    return path.as_posix()


@unittest.skipUnless(BASH, "bash non disponibile")
class UnisciTappaBehaviourTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="unisci-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
        }
        self.origin = self.tmp / "origin.git"
        self.main = self.tmp / "principale"
        self.wt = self.tmp / "wt-feat"
        self.git(self.tmp, "init", "-q", "--bare", "-b", "main", _p(self.origin))
        self.git(self.tmp, "init", "-q", "-b", "main", _p(self.main))
        (self.main / "a.txt").write_text("a\n", encoding="utf-8")
        self.git(self.main, "add", "a.txt")
        self.git(self.main, "commit", "-q", "-m", "base")
        self.git(self.main, "remote", "add", "origin", _p(self.origin))
        self.git(self.main, "push", "-q", "origin", "main")
        self.git(self.main, "branch", "altro")  # gia' unito a main
        self.git(self.main, "worktree", "add", "-q", "-b", "feat", _p(self.wt))
        (self.wt / "f.txt").write_text("f\n", encoding="utf-8")
        self.git(self.wt, "add", "f.txt")
        self.git(self.wt, "commit", "-q", "-m", "feat")
        self.git(self.wt, "push", "-q", "origin", "feat")
        self.sha = self.git(self.wt, "rev-parse", "HEAD").strip()
        bindir = self.tmp / "bin"
        bindir.mkdir()
        gh = bindir / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8", newline="\n")
        gh.chmod(0o755)
        names = [f"quality (3.{v})" for v in (10, 11, 12, 13)] * 2
        rollup = {
            "isDraft": False,
            "statusCheckRollup": [
                {"name": n, "status": "COMPLETED", "conclusion": "SUCCESS"} for n in names
            ],
        }
        self.rollup = self.tmp / "rollup.json"
        self.rollup.write_text(json.dumps(rollup), encoding="utf-8")
        self.log = self.tmp / "gh.log"
        self.fake = {
            "PATH": _p(bindir) + os.pathsep + self.env["PATH"],
            "PYTHON": _p(Path(sys.executable)),
            "FAKE_STATE": "OPEN",
            "FAKE_SHA": self.sha,
            "FAKE_HEAD": "feat",
            "FAKE_ROLLUP": _p(self.rollup),
            "FAKE_LOG": _p(self.log),
        }

    def git(self, cwd: Path, *args: str) -> str:
        done = subprocess.run(
            ["git", *args], cwd=cwd, env=self.env, capture_output=True, text=True, check=True
        )
        return done.stdout

    def run_script(self, **extra: str) -> subprocess.CompletedProcess:
        env = {**self.env, **self.fake, **extra}
        return subprocess.run(
            [BASH, _p(SCRIPT), "7"],
            cwd=self.main,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    def heads(self) -> str:
        return self.git(
            self.main, "for-each-ref", "refs/heads", "--format=%(refname) %(objectname)"
        )

    def remote_has(self, branch: str) -> bool:
        return bool(self.git(self.origin, "branch", "--list", branch).strip())

    def test_normal_case_removes_only_the_pr_branch_and_its_clean_worktree(self):
        done = self.run_script()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("merge", self.log.read_text(encoding="utf-8"))
        self.assertFalse(self.wt.exists())
        self.assertNotIn("refs/heads/feat ", self.heads())
        self.assertFalse(self.remote_has("feat"))
        self.assertIn("refs/heads/altro ", self.heads())  # un altro branch gia' unito resta
        self.assertIn("refs/heads/main ", self.heads())

    def test_main_folder_not_on_main_keeps_every_local_branch(self):
        self.git(self.main, "checkout", "-q", "altro")
        before = self.heads()
        done = self.run_script()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.heads(), before)
        self.assertEqual(self.git(self.main, "rev-parse", "--abbrev-ref", "HEAD").strip(), "altro")
        self.assertIn("non è su main", done.stdout)

    def test_untracked_file_keeps_the_worktree(self):
        (self.wt / "nuovo.txt").write_text("non salvato\n", encoding="utf-8")
        done = self.run_script()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue((self.wt / "nuovo.txt").exists())
        self.assertIn("refs/heads/feat ", self.heads())

    def test_unpushed_commit_keeps_branch_and_worktree(self):
        (self.wt / "dopo.txt").write_text("dopo\n", encoding="utf-8")
        self.git(self.wt, "add", "dopo.txt")
        self.git(self.wt, "commit", "-q", "-m", "dopo la PR, mai spinto")
        tip = self.git(self.wt, "rev-parse", "HEAD").strip()
        done = self.run_script()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(self.wt.exists())
        self.assertIn(f"refs/heads/feat {tip}", self.heads())
        self.assertIn("commit che non sono nella PR", done.stdout)

    def test_fork_pr_skips_remote_delete_and_local_cleanup(self):
        done = self.run_script(FAKE_CROSS="true")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(self.wt.exists())
        self.assertIn("refs/heads/feat ", self.heads())
        self.assertTrue(self.remote_has("feat"))

    def test_already_merged_pr_is_still_cleaned_with_the_same_checks(self):
        done = self.run_script(FAKE_STATE="MERGED")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertFalse(self.log.exists())  # nessun nuovo merge
        self.assertFalse(self.wt.exists())

    def test_reused_remote_branch_name_survives_when_pr_is_already_merged(self):
        altro_clone = self.tmp / "altro-clone"
        self.git(self.tmp, "clone", "-q", _p(self.origin), _p(altro_clone))
        self.git(altro_clone, "checkout", "-q", "feat")
        (altro_clone / "nuovo-lavoro.txt").write_text("n" + chr(10), encoding="utf-8")
        self.git(altro_clone, "add", "nuovo-lavoro.txt")
        self.git(altro_clone, "commit", "-q", "-m", "lavoro nuovo sullo stesso nome")
        self.git(altro_clone, "push", "-q", "origin", "feat")
        nuovo = self.git(altro_clone, "rev-parse", "HEAD").strip()
        done = self.run_script(FAKE_STATE="MERGED")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(self.remote_has("feat"))
        self.assertEqual(self.git(self.origin, "rev-parse", "feat").strip(), nuovo)
        self.assertIn("non cancellato", done.stdout)

    def test_already_merged_pr_with_untracked_file_is_left_alone(self):
        (self.wt / "nuovo.txt").write_text("x\n", encoding="utf-8")
        done = self.run_script(FAKE_STATE="MERGED")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue((self.wt / "nuovo.txt").exists())

    def test_non_green_pr_is_not_merged_and_nothing_is_touched(self):
        data = json.loads(self.rollup.read_text(encoding="utf-8"))
        data["statusCheckRollup"] = data["statusCheckRollup"][:7]
        self.rollup.write_text(json.dumps(data), encoding="utf-8")
        done = self.run_script()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertFalse(self.log.exists())
        self.assertTrue(self.wt.exists())

    def test_syntax(self):
        done = subprocess.run(
            [BASH, "-n"], input=SCRIPT.read_bytes().replace(b"\r\n", b"\n"), capture_output=True
        )
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))


class ControlliPrTest(unittest.TestCase):
    def esito(self, names):
        data = {
            "isDraft": False,
            "statusCheckRollup": [
                {"name": n, "status": "COMPLETED", "conclusion": "SUCCESS"} for n in names
            ],
        }
        done = subprocess.run(
            [sys.executable, "-I", str(ROOT / "scripts" / "controlli_pr.py"), "esito"],
            input=json.dumps(data),
            capture_output=True,
            text=True,
        )
        return done.stdout.strip()

    def test_needs_two_green_checks_for_each_distinct_name(self):
        full = [f"quality (3.{v})" for v in (10, 11, 12, 13)] * 2
        self.assertTrue(self.esito(full).startswith("unisci"))
        self.assertTrue(self.esito(["quality (3.10)"] * 8).startswith("no"))
        self.assertTrue(self.esito(full[:7]).startswith("no"))


if __name__ == "__main__":
    unittest.main()
