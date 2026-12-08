"""One persisted outcome across restart, rollback and concurrent submissions."""

import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from ryzhuk_os.contracts.common import ContractConflict
from ryzhuk_os.durable import PolicyError, WorkflowEngine, replay
from ryzhuk_os.store import Store
from tests.test_durable import make_order, transition


class WorkflowAtomicStepTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "workflow.sqlite"

    @contextmanager
    def connect(self):
        store = Store(self.path)
        try:
            yield store, WorkflowEngine(store.workflow_store, store.contracts)
        finally:
            store.close()

    def register(self, store, order):
        store.contracts.save(order)
        return store.contracts.get(order.CONTRACT_TYPE, order.id)

    def test_checkpoint_error_rolls_back_order_transition_and_audit(self):
        with self.connect() as (store, engine):
            order = self.register(store, make_order())
            command = transition(order.id, "clarified", idempotency_key="op-1")
            with patch.object(
                engine.store, "_insert_checkpoint", side_effect=OSError("test failure")
            ):
                with self.assertRaisesRegex(OSError, "test failure"):
                    engine.apply(order, command)
        with self.connect() as (store, engine):
            self.assertEqual(store.contracts.get(order.CONTRACT_TYPE, order.id), order)
            self.assertEqual(store.workflow_store.transitions(order.id), [])
            self.assertIsNone(engine.restore(order.id))
            events = store.contracts.events(order.id)
            self.assertEqual(len(events), 1)
            self.assertEqual(engine.apply(order, command).status.value, "clarified")

    def test_parallel_revisions_allow_one_step_and_retry_is_not_duplicate(self):
        with self.connect() as (store, _engine):
            order = self.register(store, make_order())
        barrier = threading.Barrier(2)
        commands = [
            transition(order.id, "clarified", idempotency_key=f"request-{i}") for i in range(2)
        ]

        def attempt(command):
            with self.connect() as (_store, engine):
                barrier.wait(timeout=5)
                try:
                    return engine.apply(order, command)
                except ContractConflict:
                    return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(attempt, commands))
        self.assertEqual(sum(r is not None for r in outcomes), 1)
        with self.connect() as (store, engine):
            winner = commands[0] if outcomes[0] else commands[1]
            self.assertEqual(engine.apply(order, winner), engine.restore(order.id))
            self.assertEqual(len(store.workflow_store.transitions(order.id)), 1)
            other = self.register(store, replace(make_order(), id="another-order"))
            with self.assertRaisesRegex(ContractConflict, "different step"):
                engine.apply(other, replace(winner, work_order_id=other.id))
            self.assertEqual(store.contracts.get(other.CONTRACT_TYPE, other.id), other)

    def test_plan_review_and_release_keep_gates_after_reopen(self):
        with self.connect() as (store, engine):
            order = self.register(store, replace(make_order(), reviews=("review@1",)))
            for state in (
                "clarified",
                "scoped",
                "risk_assessed",
                "planned",
                "approved",
                "queued",
                "running",
                "self_checked",
                "independent_review",
                "integration_review",
                "release_candidate",
                "human_approval",
            ):
                order = engine.apply(order, transition(order.id, state))
        with self.connect() as (store, engine):
            self.assertEqual(engine.restore(order.id), order)
            with self.assertRaisesRegex(PolicyError, "missing evidence"):
                engine.apply(order, transition(order.id, "released"))
            released = engine.apply(order, transition(order.id, "released", evidence=("test@1",)))
            self.assertEqual(released, store.contracts.get(order.CONTRACT_TYPE, order.id))
            self.assertEqual(replay(store.workflow_store, order.id, "draft"), "released")
