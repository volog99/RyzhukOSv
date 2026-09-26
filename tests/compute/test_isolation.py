"""Isolamento e scheduling multi-agente (Task 12)."""

from __future__ import annotations

import unittest

from ryzhuk_os.compute.isolation import (
    FairScheduler,
    WorkspaceBinding,
    WorkspaceConflictError,
    WorkspaceIsolation,
)


class TestWorkspaceIsolation(unittest.TestCase):
    def test_bind_and_lookup(self):
        iso = WorkspaceIsolation()
        binding = WorkspaceBinding("a1", "m1", "/ws/a1")
        iso.bind(binding)
        self.assertEqual(iso.binding_for("a1"), binding)

    def test_conflicting_writes_are_prevented(self):
        iso = WorkspaceIsolation()
        iso.acquire("a1", "/ws/shared")
        with self.assertRaises(WorkspaceConflictError):
            iso.acquire("a2", "/ws/shared")
        # lo stesso agente può ri-accedere al proprio workspace
        self.assertTrue(iso.acquire("a1", "/ws/shared"))

    def test_release_frees_workspace(self):
        iso = WorkspaceIsolation()
        iso.acquire("a1", "/ws/x")
        iso.release("a1", "/ws/x")
        self.assertTrue(iso.acquire("a2", "/ws/x"))

    def test_conflicting_agents_share_workspace(self):
        iso = WorkspaceIsolation()
        iso.bind(WorkspaceBinding("a1", "m1", "/ws/shared"))
        iso.bind(WorkspaceBinding("a2", "m2", "/ws/shared"))
        self.assertTrue(iso.conflicting("a1", "a2"))


class TestFairScheduler(unittest.TestCase):
    def test_exceeds_limit_queues(self):
        sched = FairScheduler(max_per_agent=1)
        sched.submit("a1", "t1")
        result = sched.submit("a1", "t2")
        self.assertEqual(result["status"], "queued")

    def test_finish_dispatches_queued(self):
        sched = FairScheduler(max_per_agent=1)
        sched.submit("a1", "t1")
        sched.submit("a1", "t2")
        sched.finish("a1")
        # t2 viene promosso automaticamente
        self.assertEqual(sched.running_count("a1"), 1)
        self.assertEqual(sched.queue_length(), 0)

    def test_fair_across_agents(self):
        sched = FairScheduler(max_per_agent=1)
        sched.submit("a1", "x")
        sched.submit("a2", "y")
        self.assertEqual(sched.running_count("a1"), 1)
        self.assertEqual(sched.running_count("a2"), 1)
        self.assertEqual(sched.queue_length(), 0)


if __name__ == "__main__":
    unittest.main()
