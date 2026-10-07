import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.user_tools import EditEngine, is_risky


class TestEditEngine(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.engine = EditEngine(self.dir)
        self.path = Path(self.dir) / "f.txt"

    def test_preview_does_not_touch_the_file(self):
        self.path.write_text("riga uno", encoding="utf-8")
        preview = self.engine.preview_edit("f.txt", "uno", "due")
        self.assertEqual(preview, "riga due")
        self.assertEqual(self.path.read_text(encoding="utf-8"), "riga uno")

    def test_apply_edits_and_creates_a_backup(self):
        self.path.write_text("riga uno", encoding="utf-8")
        self.engine.apply_edit("f.txt", "uno", "due")
        self.assertEqual(self.path.read_text(encoding="utf-8"), "riga due")
        self.assertEqual(
            Path(self.dir, "f.txt.bak").read_text(encoding="utf-8"), "riga uno"
        )

    def test_undo_restores_the_previous_content(self):
        self.path.write_text("riga uno", encoding="utf-8")
        self.engine.apply_edit("f.txt", "uno", "due")
        self.engine.undo()
        self.assertEqual(self.path.read_text(encoding="utf-8"), "riga uno")

    def test_edits_are_confined_to_the_root(self):
        with self.assertRaises(ContractValidationError):
            self.engine.apply_edit("../fuori.txt", "x", "y")

    def test_a_missing_target_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            self.engine.preview_edit("f.txt", "assente", "x")

    def test_delete_requires_approval(self):
        self.path.write_text("x", encoding="utf-8")
        with self.assertRaises(ContractValidationError):
            self.engine.delete_file("f.txt")
        self.engine.delete_file("f.txt", approved=True)
        self.assertFalse(self.path.exists())

    def test_execute_requires_approval(self):
        with self.assertRaises(ContractValidationError):
            self.engine.execute("rm -rf /")
        self.assertEqual(self.engine.execute("pytest", approved=True), "pytest")

    def test_an_empty_command_is_rejected_even_when_approved(self):
        with self.assertRaises(ContractValidationError):
            self.engine.execute("   ", approved=True)


class TestRiskyClassification(unittest.TestCase):
    def test_risky_operations_are_known(self):
        self.assertTrue(is_risky("delete-file"))
        self.assertTrue(is_risky("execute-command"))
        self.assertTrue(is_risky("install-package"))
        self.assertFalse(is_risky("apply-edit"))
        self.assertFalse(is_risky("preview-edit"))


if __name__ == "__main__":
    unittest.main()
