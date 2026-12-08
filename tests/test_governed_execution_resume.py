"""Restart and replay behavior of the real governed execution path."""

import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from ryzhuk_os.governed_runtime import GovernedAgentRuntime
from ryzhuk_os.store import Store
from ryzhuk_os.work_orders import WorkOrderClaimError


class GovernedResumeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "resume.sqlite"
        self.calls = []
        calls = self.calls

        class Adapter:
            def execute(self, request):
                calls.append(request.agent_id)
                return {"completed": True, "costUsd": 0.0}

        self.adapter = Adapter()

    @contextmanager
    def connect(self, *, with_ledger: bool = False):
        store = Store(self.path)
        options = {"ledger": store.ledger} if with_ledger else {}
        try:
            yield GovernedAgentRuntime(
                store.contracts,
                authorize=lambda _request: True,
                workflow_store=store.workflow_store,
                **options,
            )
        finally:
            store.close()

    def create(self, runtime):
        return runtime.work_orders.create(
            project_id="p",
            title="Guida",
            objective="Prepara la guida",
            assigned_agent="review",
        )

    def test_completed_work_returns_original_result_on_reopen(self):
        with self.connect() as runtime:
            order = self.create(runtime)
            completed = runtime.execute(order.id, self.adapter)
            self.assertEqual(completed.status, "succeeded")
            # An older server may already have written this unrelated marker.
            runtime.durable.checkpoint(order.id, "execution_requested", {"agentId": "review"})
        with self.connect() as runtime:
            repeat = runtime.execute(order.id, self.adapter)
            self.assertEqual(repeat.execution_id, completed.execution_id)
            self.assertEqual(repeat.result, completed.result)
            self.assertEqual(runtime.work_orders.get(order.id).state, "completed")
        self.assertEqual(self.calls, ["review"])

    def test_restart_after_unknown_outcome_never_reinvokes_adapter(self):
        with self.connect() as runtime:
            order = self.create(runtime)
            runtime.work_orders.start(order.id)
            runtime.durable.checkpoint(order.id, "execution_running", {})
        with self.connect() as runtime:
            with self.assertRaisesRegex(WorkOrderClaimError, "esito.*non è confermato"):
                runtime.execute(order.id, self.adapter)
            self.assertEqual(runtime.work_orders.get(order.id).state, "in_progress")
        self.assertEqual(self.calls, [])

    def fail_after_claim(self, runtime, order):
        """The evaluator breaks after the adapter ran: the outcome is unconfirmed."""
        original = runtime.agent_loop.evaluator

        def broken(_cycle):
            raise RuntimeError("valutatore giù")

        runtime.agent_loop.evaluator = broken
        try:
            with self.assertRaisesRegex(RuntimeError, "valutatore"):
                runtime.execute(order.id, self.adapter)
        finally:
            runtime.agent_loop.evaluator = original
        return runtime.durable.latest(order.id)

    def test_plain_retry_after_unconfirmed_outcome_stays_blocked(self):
        with self.connect(with_ledger=True) as runtime:
            order = self.create(runtime)
            running = self.fail_after_claim(runtime, order)
            self.assertEqual(running.status, "execution_running")
            runtime.work_orders.retry(order.id)
            with self.assertRaisesRegex(WorkOrderClaimError, "esito.*non è confermato"):
                runtime.execute(order.id, self.adapter)
        self.assertEqual(self.calls, ["review"])

    def test_operator_acknowledgement_unblocks_and_is_written_to_the_ledger(self):
        with self.connect(with_ledger=True) as runtime:
            order = self.create(runtime)
            running = self.fail_after_claim(runtime, order)
            reopened = runtime.retry_unconfirmed(
                order.id,
                expected_position=running.position,
                operator_id="capo",
                reason="verificato: nessun effetto esterno",
            )
            self.assertEqual(reopened.state, "assigned")
            self.assertEqual(runtime.durable.latest(order.id).status, "execution_failed")
            row = runtime.ledger.read(limit=1)[0]
            self.assertEqual(row["actor"], "operatore")
            self.assertIn(order.id, row["detail"])
            self.assertIn("verificato", row["detail"])
            cycle = runtime.execute(order.id, self.adapter)
            self.assertEqual(cycle.status, "succeeded")
            self.assertEqual(runtime.work_orders.get(order.id).state, "completed")
        self.assertEqual(self.calls, ["review", "review"])

    def test_acknowledgement_after_restart_reopens_an_in_progress_order(self):
        with self.connect() as runtime:
            order = self.create(runtime)
            runtime.work_orders.start(order.id)
            runtime.durable.checkpoint(order.id, "execution_running", {})
        with self.connect(with_ledger=True) as runtime:
            position = runtime.durable.latest(order.id).position
            runtime.retry_unconfirmed(
                order.id, expected_position=position, operator_id="capo", reason="verificato"
            )
            runtime.execute(order.id, self.adapter)
            self.assertEqual(runtime.work_orders.get(order.id).state, "completed")
        self.assertEqual(self.calls, ["review"])

    def test_acknowledgement_needs_ledger_and_the_current_reservation(self):
        with self.connect() as runtime:
            order = self.create(runtime)
            running = self.fail_after_claim(runtime, order)
            with self.assertRaisesRegex(WorkOrderClaimError, "registro"):
                runtime.retry_unconfirmed(
                    order.id, expected_position=running.position, operator_id="capo", reason="x"
                )
        with self.connect(with_ledger=True) as runtime:
            for position, operator in ((running.position + 1, "capo"), (running.position, "")):
                with self.assertRaises(WorkOrderClaimError):
                    runtime.retry_unconfirmed(
                        order.id, expected_position=position, operator_id=operator, reason="x"
                    )
            self.assertEqual(runtime.durable.latest(order.id).status, "execution_running")
            runtime.work_orders.retry(order.id)
            with self.assertRaisesRegex(WorkOrderClaimError, "esito.*non è confermato"):
                runtime.execute(order.id, self.adapter)
        self.assertEqual(self.calls, ["review"])

    def test_result_write_failure_rolls_back_completion_and_prevents_replay(self):
        with self.connect() as runtime:
            order = self.create(runtime)
            store = runtime.durable.workflow_store
            insert = store._insert_checkpoint

            def interrupted(cp):
                if cp.status == "execution_returned":
                    raise RuntimeError("local receipt write interrupted")
                return insert(cp)

            with patch.object(store, "_insert_checkpoint", side_effect=interrupted):
                with self.assertRaisesRegex(WorkOrderClaimError, "Esito non registrato"):
                    runtime.execute(order.id, self.adapter)
            self.assertEqual(self.calls, ["review"])
        with self.connect() as runtime:
            self.assertEqual(runtime.work_orders.get(order.id).state, "in_progress")
            self.assertEqual(runtime.durable.latest(order.id).status, "execution_running")
            with self.assertRaisesRegex(WorkOrderClaimError, "esito.*non è confermato"):
                runtime.execute(order.id, self.adapter)
        self.assertEqual(self.calls, ["review"])

    def test_restart_finalizes_saved_receipt_without_invoking_adapter(self):
        with self.connect() as runtime:
            order = self.create(runtime)
            store = runtime.durable.workflow_store
            insert = store._insert_checkpoint

            def interrupted(cp):
                if cp.status == "execution_succeeded":
                    raise RuntimeError("local state write interrupted")
                return insert(cp)

            with patch.object(store, "_insert_checkpoint", side_effect=interrupted):
                with self.assertRaisesRegex(
                    WorkOrderClaimError, "Risultato ricevuto ma non registrato"
                ):
                    runtime.execute(order.id, self.adapter)
            self.assertEqual(self.calls, ["review"])
        with self.connect() as runtime:
            self.assertEqual(runtime.durable.latest(order.id).status, "execution_returned")
            self.assertEqual(runtime.work_orders.get(order.id).state, "in_progress")
            resumed = runtime.execute(order.id, self.adapter)
            self.assertEqual(resumed.result, {"completed": True, "costUsd": 0.0})
            self.assertEqual(runtime.work_orders.get(order.id).state, "completed")
        self.assertEqual(self.calls, ["review"])

    def test_process_crash_does_not_repeat_an_external_effect(self):
        # The child leaves without a Python finally/close, during the SQLite write.
        # The fake effect is observable independently from the work database.
        worker = """
import os
import sys
from pathlib import Path
from unittest.mock import patch

from ryzhuk_os.governed_runtime import GovernedAgentRuntime
from ryzhuk_os.store import Store

path, order, log, interrupted_status = sys.argv[1:]
store = Store(Path(path))
runtime = GovernedAgentRuntime(
    store.contracts, authorize=lambda _request: True, workflow_store=store.workflow_store
)

class Adapter:
    def execute(self, request):
        with Path(log).open("a", encoding="utf-8") as file:
            print(request.agent_id, file=file)
        return {"completed": True, "costUsd": 0.0}

insert = store.workflow_store._insert_checkpoint

def interrupt(checkpoint):
    if checkpoint.status == interrupted_status:
        os._exit(73)
    return insert(checkpoint)

with patch.object(store.workflow_store, "_insert_checkpoint", side_effect=interrupt):
    runtime.execute(order, Adapter())
"""
        for status in ("execution_returned", "execution_succeeded"):
            with self.subTest(interruption=status):
                log = self.path.with_name(status + ".txt")
                with self.connect() as runtime:
                    order = self.create(runtime)
                crashed = subprocess.run(
                    [sys.executable, "-c", worker, str(self.path), order.id, str(log), status],
                    cwd=Path(__file__).resolve().parents[1],
                    capture_output=True,
                    timeout=15,
                )
                self.assertEqual(crashed.returncode, 73, crashed.stderr.decode(errors="replace"))
                self.assertEqual(log.read_text(encoding="utf-8").splitlines(), ["review"])
                with self.connect() as runtime:
                    self.assertEqual(runtime.work_orders.get(order.id).state, "in_progress")
                    if status == "execution_returned":
                        self.assertEqual(
                            runtime.durable.latest(order.id).status, "execution_running"
                        )
                        with self.assertRaisesRegex(WorkOrderClaimError, "esito.*non è confermato"):
                            runtime.execute(order.id, self.adapter)
                    else:
                        self.assertEqual(
                            runtime.durable.latest(order.id).status, "execution_returned"
                        )
                        resumed = runtime.execute(order.id, self.adapter)
                        self.assertEqual(resumed.result, {"completed": True, "costUsd": 0.0})
                        self.assertEqual(runtime.work_orders.get(order.id).state, "completed")
                self.assertEqual(self.calls, [])

    def test_reassignment_prevents_old_executor_from_reserving(self):
        with self.connect() as runtime:
            old = self.create(runtime)
        with self.connect() as other:
            other.work_orders.assign(old.id, "new-review")
        with self.connect() as runtime:
            with self.assertRaises(WorkOrderClaimError):
                runtime.durable.execute(old.id, self.adapter, expected=old)
            self.assertIsNone(runtime.durable.latest(old.id))
            self.assertEqual(runtime.work_orders.get(old.id).assigned_agent, "new-review")
            runtime.execute(old.id, self.adapter)
        self.assertEqual(self.calls, ["new-review"])

    def test_reservation_write_failure_rolls_back_order_claim(self):
        with self.connect() as runtime:
            order = self.create(runtime)
            store = runtime.durable.workflow_store
            with patch.object(store, "_insert_checkpoint", side_effect=RuntimeError("test")):
                with self.assertRaisesRegex(WorkOrderClaimError, "reservation could not be saved"):
                    runtime.execute(order.id, self.adapter)
            self.assertEqual(self.calls, [])
        with self.connect() as runtime:
            self.assertIsNone(runtime.durable.latest(order.id))
            self.assertEqual(runtime.work_orders.get(order.id).state, "assigned")
            runtime.execute(order.id, self.adapter)
        self.assertEqual(self.calls, ["review"])

    def test_two_connections_reserve_one_execution(self):
        with self.connect() as runtime:
            order = self.create(runtime)
        barrier = threading.Barrier(2)

        def reserve():
            with self.connect() as runtime:
                barrier.wait(timeout=5)
                return runtime.durable.workflow_store.begin_work_execution(order.id)

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = [pool.submit(reserve), pool.submit(reserve)]
            results = [f.result(timeout=10) for f in outcomes]
        self.assertEqual(sum(acquired for _, acquired in results), 1)
        self.assertEqual(results[0][0].id, results[1][0].id)
