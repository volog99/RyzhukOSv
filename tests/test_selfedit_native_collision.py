"""Real self-edit regression tests without GitHub Actions or providers."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ryzhuk_os import files, selfedit
from ryzhuk_os.store import Store


class SelfEditNativeCollisionTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "sample.py").write_text("before\n", encoding="utf-8")
        (self.root / "other.py").write_text("unrelated\n", encoding="utf-8")
        self.store = Store(path=self.root / "data" / "hub.sqlite3")
        self.addCleanup(self.store.close)
        self.editor = selfedit.Editor(self.store, self.root)
        self.agent = self.store.add_agent(name="Coder")

    def propose(self):
        return self.editor.propose(self.agent, "sample.py", "before", "after")

    def test_success_and_safe_manual_rollback(self):
        p = self.propose()
        self.editor.run_tests = lambda: (True, "ok")
        result = self.editor.apply(p["id"])
        self.assertTrue(result["applied"])
        self.assertEqual((self.root / "sample.py").read_text(), "after\n")
        self.assertTrue((self.root / ".ryzhuk-native-edits").exists())
        files.write(self.root, "other.py", "another\n")
        self.editor.rollback(p["id"])
        self.assertEqual((self.root / "sample.py").read_text(), "before\n")
        self.assertEqual((self.root / "other.py").read_text(), "another\n")

    def test_failed_tests_rollback_without_clobber(self):
        p = self.propose()
        self.editor.run_tests = lambda: (False, "failing suite")
        result = self.editor.apply(p["id"])
        self.assertFalse(result["applied"])
        self.assertTrue(result["rolledBack"])
        self.assertEqual((self.root / "sample.py").read_text(), "before\n")
        self.assertEqual(self.store.proposal(p["id"])["state"], "annullata")

    def test_concurrent_modification_prevents_test_rollback(self):
        p = self.propose()

        def tests():
            opened = files.read(self.root, "sample.py")
            files.write(
                self.root,
                "sample.py",
                "modified_by_other\n",
                expected_sha256=opened["sha256"],
            )
            return False, "test failure"

        self.editor.run_tests = tests
        result = self.editor.apply(p["id"])
        self.assertFalse(result["applied"])
        self.assertFalse(result["rolledBack"])
        self.assertTrue(result["warning"])
        self.assertEqual((self.root / "sample.py").read_text(), "modified_by_other\n")
        stored = self.store.proposal(p["id"])
        self.assertEqual(stored["state"], "conflitto")
        self.assertTrue(Path(stored["backup"]).exists())

    def test_manual_rollback_rejects_later_edits(self):
        p = self.propose()
        self.editor.run_tests = lambda: (True, "ok")
        self.editor.apply(p["id"])
        opened = files.read(self.root, "sample.py")
        files.write(self.root, "sample.py", "third\n", expected_sha256=opened["sha256"])
        with self.assertRaises(selfedit.EditError):
            self.editor.rollback(p["id"])
        self.assertEqual((self.root / "sample.py").read_text(), "third\n")

    def test_selected_hunks_use_shared_revision_gate(self):
        p = self.propose()
        self.editor.run_tests = lambda: (True, "ok")
        result = self.editor.apply_hunks(p["id"], [0])
        self.assertTrue(result["applied"])
        self.assertEqual((self.root / "sample.py").read_text(), "after\n")
        self.editor.rollback(p["id"])
        self.assertEqual((self.root / "sample.py").read_text(), "before\n")


if __name__ == "__main__":
    unittest.main()
