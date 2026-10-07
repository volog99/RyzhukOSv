import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.worktree import PathEscapeError, Worktree


class TestWorktree(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(
            lambda: __import__("shutil").rmtree(self.base, ignore_errors=True)
        )

    def test_write_and_read_round_trip(self):
        worktree = Worktree.create(self.base, task_id="t-1")
        worktree.write_text("sub/file.txt", "ciao")
        self.assertEqual(worktree.read_text("sub/file.txt"), "ciao")
        self.assertEqual(worktree.list("sub"), ["file.txt"])

    def test_a_parent_traversal_is_rejected(self):
        worktree = Worktree.create(self.base, task_id="t-2")
        with self.assertRaises(PathEscapeError):
            worktree.resolve("../fuori.txt")

    def test_an_absolute_path_outside_is_rejected(self):
        worktree = Worktree.create(self.base, task_id="t-3")
        outside = self.base / "other" / "file.txt"
        with self.assertRaises(PathEscapeError):
            worktree.resolve(str(outside))

    def test_a_disallowed_capability_is_refused(self):
        worktree = Worktree.create(
            self.base, task_id="t-4", allowed_capabilities=("read",)
        )
        with self.assertRaises(PermissionError):
            worktree.write_text("x.txt", "no")

    def test_network_is_gated_by_default(self):
        worktree = Worktree.create(self.base, task_id="t-5")
        self.assertFalse(worktree.allow("network"))
        networked = Worktree.create(self.base, task_id="t-6", network=True)
        self.assertTrue(networked.allow("network"))

    def test_destroy_removes_the_worktree(self):
        worktree = Worktree.create(self.base, task_id="t-7")
        worktree.write_text("a.txt", "dato")
        worktree.destroy()
        self.assertFalse(worktree.root.exists())


if __name__ == "__main__":
    unittest.main()
