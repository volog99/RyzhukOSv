"""Cross-connection queue claims in the same SQLite archive."""

import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from ryzhuk_os.agent_lifecycle import AgentLifecycle
from ryzhuk_os.agent_recovery import AgentRecovery
from ryzhuk_os.durable import WorkflowCheckpoint, WorkflowStore


class QueueConcurrencyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db_path = Path(folder.name) / "queue.sqlite"

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.db_path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            yield WorkflowStore(db, threading.Lock())
        finally:
            db.close()

    def test_multiple_workers_claim_each_item_once(self):
        with self.connect() as queue:
            submitted = {queue.enqueue("order-" + str(i), i % 4, {}).id for i in range(24)}
        barrier = threading.Barrier(6)

        def claim():
            taken = []
            with self.connect() as queue:
                barrier.wait(timeout=5)
                while item := queue.dequeue():
                    taken.append(item.id)
            return taken

        with ThreadPoolExecutor(max_workers=6) as pool:
            batches = [pool.submit(claim) for _ in range(6)]
            ids = [row for batch in batches for row in batch.result(timeout=10)]
        self.assertEqual(len(ids), len(submitted))
        self.assertEqual(set(ids), submitted)
        with self.connect() as reopened:
            self.assertIsNone(reopened.dequeue())

    def test_recovery_does_not_requeue_a_refreshed_or_new_attempt(self):
        with self.connect() as observer, self.connect() as worker:
            observer.enqueue("order", 7, {"test": True})
            original = worker.dequeue()
            refreshed = worker.heartbeat(original.id)
            self.assertNotEqual(original.heartbeat_at, refreshed.heartbeat_at)
            self.assertIsNone(observer.requeue_stale(original))
            self.assertIsNone(observer.dequeue())

            requeued = observer.requeue_stale(refreshed)
            self.assertEqual(requeued.status, "pending")
            attempt = worker.dequeue()
            self.assertEqual(attempt.id, original.id)
            self.assertEqual(attempt.priority, original.priority)
            self.assertEqual(attempt.payload, original.payload)
            self.assertIsNone(observer.requeue_stale(refreshed))
            self.assertIsNone(observer.dequeue())

    def test_recovery_reports_only_an_observation_actually_requeued(self):
        with self.connect() as observer, self.connect() as worker:
            observer.enqueue("order", 1, {})
            original = worker.dequeue()
            observer.checkpoint(WorkflowCheckpoint("cp-test", "order", "paused", 1))
            worker.heartbeat(original.id)

            class OldScan:
                def stale_items(self, _timeout):
                    return [original]

                requeue_stale = observer.requeue_stale
                latest_checkpoint = observer.latest_checkpoint

            report = AgentRecovery(AgentLifecycle(), OldScan()).recover(now=100)
            self.assertEqual(report.stale_queue_items, (original.id,))
            self.assertEqual(report.restored_work_orders, ())
