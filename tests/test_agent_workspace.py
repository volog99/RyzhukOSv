import sqlite3
import threading
import unittest

from ryzhuk_os.agent_message_bus import AgentMessage, AgentMessageBus
from ryzhuk_os.agent_workspace import AgentWorkspace
from ryzhuk_os.artifact_store import ArtifactStore
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.work_orders import WorkOrderEngine


class AgentWorkspaceTests(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        self.repo = ContractRepository(db, threading.RLock())
        self.bus = AgentMessageBus(self.repo)
        self.workspace = AgentWorkspace(
            agent_id="coder",
            repository=self.repo,
            bus=self.bus,
            artifact_store=ArtifactStore(),
        )
        self.engine = WorkOrderEngine(self.repo, self.bus)

    def test_snapshot_is_scoped_to_agent(self):
        mine = self.engine.create(
            project_id="p1",
            title="Mine",
            objective="code",
            assigned_agent="coder",
        )
        self.engine.start(mine.id)
        self.engine.create(
            project_id="p1",
            title="Other",
            objective="review",
            assigned_agent="reviewer",
        )
        snap = self.workspace.snapshot(project_id="p1")
        self.assertEqual(snap.active_work, (mine.id,))
        self.assertEqual(snap.assigned_work, ())

    def test_decision_is_a_durable_event(self):
        event_id = self.workspace.record_decision(
            project_id="p1",
            task_id="t1",
            decision="use existing router",
            rationale="avoid duplicate pricing",
        )
        snap = self.workspace.snapshot(project_id="p1")
        self.assertEqual(snap.recent_decisions, ("use existing router",))
        self.assertTrue(event_id)

    def test_artifact_is_content_addressed_and_recorded(self):
        ref = self.workspace.record_artifact(
            project_id="p1",
            task_id="t1",
            data=b"hello",
            name="result.txt",
        )
        self.assertTrue(self.workspace.artifacts.has(ref))
        events = self.repo.events("t1")
        self.assertEqual(events[-1].data["artifactRef"], ref)

    def test_send_requires_workspace_identity(self):
        with self.assertRaises(ValueError):
            self.workspace.send(
                AgentMessage(
                    type="task_assignment",
                    sender="reviewer",
                    recipient="coder",
                    summary="wrong sender",
                    project_id="p1",
                    task_id="t1",
                )
            )


if __name__ == "__main__":
    unittest.main()
