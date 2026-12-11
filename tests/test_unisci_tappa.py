"""Prova di comportamento di scripts/unisci-tappa.sh su un repository vero in una cartella temporanea.

`gh` e' finto (sta in un PATH di prova); git e' quello vero, con un `origin` bare. Si controlla cosa lo script
tocca e, soprattutto, cosa NON tocca: file non tracciati, commit non spinti, altri branch gia' uniti, il checkout
principale quando non e' su main.
"""

from __future__ import annotations

import json
import os
import re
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
  "pr checks"*) cat "$FAKE_CHECKS" ;;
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
        runs = pr_run()
        rollup = {"isDraft": False, "statusCheckRollup": [c[0] for c in runs]}
        self.rollup = self.tmp / "rollup.json"
        self.rollup.write_text(json.dumps(rollup), encoding="utf-8")
        self.checks = self.tmp / "checks.json"
        self.checks.write_text(json.dumps([c[1] for c in runs]), encoding="utf-8")
        self.log = self.tmp / "gh.log"
        self.fake = {
            "PATH": _p(bindir) + os.pathsep + self.env["PATH"],
            "PYTHON": _p(Path(sys.executable)),
            "FAKE_STATE": "OPEN",
            "FAKE_SHA": self.sha,
            "FAKE_HEAD": "feat",
            "FAKE_ROLLUP": _p(self.rollup),
            "FAKE_CHECKS": _p(self.checks),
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
        data["statusCheckRollup"] = data["statusCheckRollup"][:3]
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


VERSIONS = ("3.10", "3.11", "3.12", "3.13")
WORKFLOW = ROOT / ".github" / "workflows" / "tests.yml"
STATES = {
    "ok": {"status": "COMPLETED", "conclusion": "SUCCESS"},
    "ko": {"status": "COMPLETED", "conclusion": "FAILURE"},
    "att": {"status": "IN_PROGRESS", "conclusion": None},
    "annullato": {"status": "COMPLETED", "conclusion": "CANCELLED"},
}


def check(version, state="ok", event="pull_request", run=100):
    """Una voce di `statusCheckRollup` e la voce di `gh pr checks` dello stesso job."""
    link = f"https://github.com/o/r/actions/runs/{run}/job/{run}{version[-2:]}"
    rollup = {"name": f"quality ({version})", "detailsUrl": link, **STATES[state]}
    return rollup, {"name": rollup["name"], "event": event, "link": link}


def pr_run(state="ok", run=100):
    """Il giro pull_request di oggi: 4 controlli, uno per versione."""
    return [check(v, state, "pull_request", run) for v in VERSIONS]


def old_runs(push="ok", pr="ok"):
    """Branch col workflow vecchio: push e pull_request, 8 controlli."""
    return [check(v, push, "push", 200) for v in VERSIONS] + [
        check(v, pr, "pull_request", 300) for v in VERSIONS
    ]


class ControlliPrTest(unittest.TestCase):
    def esito(self, checks, draft=False, events=True, env=None):
        data = {"isDraft": draft, "statusCheckRollup": [c[0] for c in checks]}
        text = json.dumps(data)
        if events:
            text += "\n" + json.dumps([c[1] for c in checks])
        done = subprocess.run(
            [sys.executable, "-I", str(ROOT / "scripts" / "controlli_pr.py"), "esito"],
            input=text,
            capture_output=True,
            text=True,
            env={**os.environ, "CONTROLLI_ATTESI": "", **(env or {})},
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_four_green_pull_request_checks_merge(self):
        self.assertEqual(self.esito(pr_run()), "unisci 4/4 verdi")

    def test_a_missing_version_keeps_it_closed(self):
        verdict = self.esito(pr_run()[:3])
        self.assertTrue(verdict.startswith("no"), verdict)
        self.assertIn("quality (3.13)", verdict)

    def test_four_greens_of_one_version_are_not_enough(self):
        self.assertTrue(self.esito([check("3.10", run=r) for r in (1, 2, 3, 4)]).startswith("no"))

    def test_draft_in_progress_and_two_reds_stay_closed(self):
        self.assertEqual(self.esito(pr_run(), draft=True), "no PR in bozza")
        running = pr_run()[:3] + [check("3.13", "att")]
        self.assertTrue(self.esito(running).startswith("no 1 controlli in corso"))
        two = pr_run()[:2] + [check("3.12", "ko"), check("3.13", "ko")]
        self.assertTrue(self.esito(two).startswith("no"))

    def test_one_red_with_the_rest_green_is_rerun_once(self):
        checks = pr_run()[:2] + [check("3.12", "ko"), check("3.13")]
        self.assertEqual(self.esito(checks), "rilancia 100 quality (3.12)")

    def test_one_red_with_a_missing_version_is_not_rerun(self):
        checks = pr_run()[:2] + [check("3.12", "ko")]
        self.assertTrue(self.esito(checks).startswith("no"))

    def test_old_workflow_branches_with_eight_checks_still_merge(self):
        self.assertEqual(self.esito(old_runs()), "unisci 8/4 verdi")
        self.assertEqual(self.esito(old_runs(), env={"CONTROLLI_ATTESI": "8"}), "unisci 8/8 verdi")
        red_push = old_runs()
        red_push[1] = check("3.11", "ko", "push", 200)
        self.assertEqual(self.esito(red_push), "rilancia 200 quality (3.11)")

    def test_conflicting_pr_with_only_push_checks_stays_closed(self):
        verdict = self.esito(old_runs()[:4])
        self.assertTrue(verdict.startswith("no"), verdict)
        self.assertIn("pull_request", verdict)

    def test_no_checks_at_all_stays_closed(self):
        self.assertTrue(self.esito([], events=False).startswith("no"))

    def test_cancelled_run_counts_only_if_superseded_by_a_green_one(self):
        superseded = [check(v, "annullato", run=90) for v in VERSIONS] + pr_run()
        self.assertEqual(self.esito(superseded), "unisci 4/4 verdi")
        alone = pr_run()[:3] + [check("3.13", "annullato")]
        verdict = self.esito(alone)
        self.assertTrue(verdict.startswith("no"), verdict)
        self.assertIn("quality (3.13)", verdict)

    def test_controlli_attesi_set_by_hand(self):
        self.assertEqual(self.esito(pr_run(), env={"CONTROLLI_ATTESI": "8"}), "no 4/8 verdi")
        self.assertTrue(self.esito(pr_run()[:3], env={"CONTROLLI_ATTESI": "1"}).startswith("no"))
        self.assertEqual(self.esito(pr_run(), env={"CONTROLLI_ATTESI": "x"}), "unisci 4/4 verdi")

    def test_unknown_events_keep_it_closed(self):
        self.assertTrue(self.esito(pr_run(), events=False).startswith("no eventi"))

    def test_other_red_status_blocks(self):
        status = (
            {"context": "altro", "state": "FAILURE"},
            {"name": "altro", "event": "", "link": ""},
        )
        self.assertTrue(self.esito(pr_run() + [status]).startswith("no"))

    def test_empty_input_is_closed(self):
        done = subprocess.run(
            [sys.executable, "-I", str(ROOT / "scripts" / "controlli_pr.py"), "esito"],
            input="",
            capture_output=True,
            text=True,
        )
        self.assertEqual(done.stdout.strip(), "no controlli non letti")

    def test_versions_match_the_workflow_matrix(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        matrix = re.search(r"python-version: \[([^\]]*)\]", text)
        self.assertIsNotNone(matrix)
        found = tuple(v.strip().strip("'\"") for v in matrix.group(1).split(","))
        self.assertEqual(found, VERSIONS)
        from scripts import controlli_pr

        self.assertEqual(controlli_pr.VERSIONI, VERSIONS)

    def test_workflow_runs_push_only_on_main_and_cancels_only_pr_runs(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^  push:\n    branches: \[main\]$")
        self.assertRegex(text, r"(?m)^  pull_request:$")
        self.assertIn("cancel-in-progress: ${{ github.event_name == 'pull_request' }}", text)
        self.assertIn("format('run-{0}', github.run_id)", text)


if __name__ == "__main__":
    unittest.main()
