"""Banco di Weave (SPEC 002 §14, SPEC 003 §12): numeri veri, piccoli, senza rete."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from scripts import banco_weave

HAS_GIT = shutil.which("git") is not None


class TestSource(unittest.TestCase):
    def test_each_agent_changes_only_its_function(self):
        base = banco_weave.source(3)
        changed = banco_weave.edit(base, 1)
        self.assertIn("return 1001", changed)
        self.assertEqual(changed.count("return 0"), 1)
        self.assertEqual(changed.count("return 2"), 1)

    def test_all_edits_are_found(self):
        text = banco_weave.source(2)
        for i in range(2):
            text = banco_weave.edit(text, i)
        self.assertEqual(banco_weave.missing_edits(text, 2), [])
        self.assertEqual(banco_weave.missing_edits(banco_weave.source(2), 2), [0, 1])


class TestWeave(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_contended_promotions_lose_nothing(self):
        row = banco_weave.run_weave(3, Path(self.tmp.name))
        self.assertEqual(row["lost_updates"], 0)
        self.assertEqual(row["integrated"], 3)
        self.assertEqual(row["head_moved"], 3)  # 2 perdenti al primo giro, 1 al secondo
        self.assertEqual(row["stale_blocked"], row["head_moved"])
        self.assertEqual(row["verifications"], 6)
        self.assertGreater(row["storage_bytes"], 0)
        self.assertGreater(row["wall_ms"], 0)

    def test_same_symbol_is_detected(self):
        row = banco_weave.run_collision_weave(Path(self.tmp.name))
        self.assertTrue(row["detected"])
        self.assertEqual(row["lost_updates"], 0)


@unittest.skipUnless(HAS_GIT, "git non disponibile")
class TestGit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_worktrees_merge_and_serial_baseline(self):
        row = banco_weave.run_git(2, Path(self.tmp.name) / "wt")
        self.assertEqual(row["lost_updates"], 0)
        self.assertEqual(row["integrated"] + row["conflicts"], 2)
        serial = banco_weave.run_serial(2, Path(self.tmp.name) / "serial")
        self.assertEqual(serial["integrated"], 2)
        self.assertEqual(serial["verifications"], 2)

    def test_same_symbol_conflicts_in_git(self):
        row = banco_weave.run_collision_git(Path(self.tmp.name))
        self.assertTrue(row["detected"])


class TestReport(unittest.TestCase):
    def test_report_has_every_section_and_empty_values(self):
        text = banco_weave.render({"agents": [], "collision": {}, "notes": []})
        for title in ("Metriche", "Domande da misurare", "Dove Weave perde", "Cosa non"):
            self.assertIn(title, text)

    def test_main_writes_the_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "weave.md"
            code = banco_weave.main(["--agents", "2", "--out", str(out), "--no-git"])
            self.assertEqual(code, 0)
            text = out.read_text(encoding="utf-8")
            self.assertIn("| weave | 2 |", text)


if __name__ == "__main__":
    unittest.main()
