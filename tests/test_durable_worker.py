"""Contract tests for heartbeat, durable queue worker and recovery."""

from ryzhuk_os.agent_lifecycle import AgentLifecycle, AgentState
from ryzhuk_os.durable import WorkflowStore
from ryzhuk_os.durable_worker import DurableWorker


def test_queue_heartbeat_and_complete():
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    store = WorkflowStore(db, __import__("threading").RLock())
    store.enqueue("wo-1", 1, {"x": 1})
    claimed = store.dequeue()
    assert claimed and store.heartbeat(claimed.id)
    done = store.complete(claimed.id)
    assert done and done.status == "completed"


def test_worker_uses_agent_lease_and_completes():
    import sqlite3
    import threading

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    store = WorkflowStore(db, threading.RLock())
    lifecycle = AgentLifecycle(default_ttl=30)

    class Execution:
        def execute(self, work_order_id, adapter, transient=False):
            return None

    worker = DurableWorker(lifecycle, store, Execution(), agent_id="agent-1")
    worker.register(now=0)
    store.enqueue("wo-1", 1, {})
    result = worker.tick(now=1, adapter_factory=lambda item: object())
    assert result and result.status == "succeeded"
    assert lifecycle.get("agent-1").state is AgentState.READY
