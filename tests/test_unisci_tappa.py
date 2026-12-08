"""Il guardiano dello script di unione: non cancella branch altrui e non tocca il checkout principale fuori da main."""

from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "unisci-tappa.sh"


class UnisciTappaTest(unittest.TestCase):
    text = SCRIPT.read_text(encoding="utf-8")

    def test_no_bulk_branch_cleanup(self):
        self.assertNotRegex(self.text, r"branch -d\b")
        self.assertNotIn("--merged", self.text)

    def test_only_the_pr_branch_is_deleted(self):
        deletes = re.findall(r'branch -D "([^"]+)"', self.text)
        self.assertEqual(deletes, ["$head"])

    def test_main_folder_untouched_unless_on_main(self):
        self.assertIn("main_ok", self.text)
        before = self.text.split('if [ "$main_ok" = 1 ]', 1)[0]
        # fetch, merge e prune nel principale stanno solo dentro i rami protetti dal controllo su main
        for op in ("fetch -q origin main", "merge -q --ff-only", "worktree prune"):
            self.assertIn(op, self.text)
        self.assertIn("= main ]; then", before)

    def test_syntax(self):
        done = subprocess.run(
            ["bash", "-n"],
            input=self.text.replace(chr(13) + chr(10), chr(10)).encode("utf-8"),
            capture_output=True,
        )
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
