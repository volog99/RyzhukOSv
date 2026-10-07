import unittest
from dataclasses import replace

from ryzhuk_os.agent_message_bus import AgentMessage, AgentMessageBus
from ryzhuk_os.agent_workspace import AgentWorkspace
from ryzhuk_os.artifact_store import ArtifactStore
from ryzhuk_os.work_orders import WorkOrderEngine


class FakeRepository:
    def __init__(self):
        self.contracts = {}
        self._events = []

    def save(self, contract, expected_revision=None):
        current = self.contracts.get((contract.CONTRACT_TYPE, contract.id))
        current_revision = getattr(current, "revision", 0) if current else 0
        expected = current_revision if expected_revision is None else expected_revision
        if expected != current_revision:
            raise ValueError("revision conflict")
        stored = replace(contract, revision=current_revision + 1)
        self.contracts[(contract.CONTRACT_TYPE, contract.id)] = stored
        return stored.revision

    def get(self, contract_type, contract_id):
        return self.contracts.get((contract_type, contract_id))

    def list(self, contract_type, project_id="", status=""):
        values = [v for (t, _), v in self.contracts.items() if t == contract_type]
        if project_id:
            values = [v for v in values if v.project_id == project_id]
        if status:
            values = [v for v in values if v.state == status]
        return values

    def append_event(self, event):
        self._events.append(event)

    def events(self, correlation_id=""):
        if correlation_id:
            return [e for e in self._events if e.correlation_id == correlation_id]
        return list(self._events)


class AgentWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.repo = FakeRepository()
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
