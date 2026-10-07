import unittest

from ryzhuk_os.secure_tool_runtime import (
    SecureToolRuntime,
    ToolManifest,
    ToolRuntimeError,
)
from ryzhuk_os.worktree import Worktree


class TestSecureToolRuntime(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.runtime = SecureToolRuntime(clock=lambda: self.now)
        self.worktree = Worktree.create(
            __import__("pathlib").Path(__import__("tempfile").mkdtemp()), "t1"
        )

    def tearDown(self):
        self.worktree.destroy()

    def manifest(self):
        return ToolManifest(
            "tool.demo", "1.0", ("read",), trusted=True, provenance=("source:owner",)
        )

    def test_quarantine_is_default_and_approval_needs_provenance(self):
        m = ToolManifest("tool.x", "1.0", ("read",), trusted=True)
        self.runtime.register(m)
        with self.assertRaises(ToolRuntimeError):
            self.runtime.issue_lease("tool.x", "a1", ("read",))
        self.runtime.register(self.manifest())
        record = self.runtime.approve("tool.demo")
        self.assertEqual(record.status, "approved")

    def test_lease_is_scoped_and_expires(self):
        self.runtime.register(self.manifest())
        self.runtime.approve("tool.demo")
        lease = self.runtime.issue_lease("tool.demo", "a1", ("read",), ttl=5)
        prepared = self.runtime.prepare_execution(
            lease.lease_id, agent_id="a1", worktree=self.worktree
        )
        self.assertEqual(prepared.tool_id, "tool.demo")
        with self.assertRaises(ToolRuntimeError):
            self.runtime.prepare_execution(
                lease.lease_id, agent_id="other", worktree=self.worktree
            )
        self.now = 1006
        with self.assertRaises(ToolRuntimeError):
            self.runtime.prepare_execution(
                lease.lease_id, agent_id="a1", worktree=self.worktree
            )

    def test_undeclared_capability_is_rejected(self):
        self.runtime.register(self.manifest())
        self.runtime.approve("tool.demo")
        with self.assertRaises(ToolRuntimeError):
            self.runtime.issue_lease("tool.demo", "a1", ("network",))


if __name__ == "__main__":
    unittest.main()
