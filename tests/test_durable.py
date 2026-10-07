import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from ryzhuk_os.contracts.common import ContractConflict
from ryzhuk_os.contracts.work_order import (
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
    WorkOrderStatus,
)
from ryzhuk_os.contracts.workflow import (
    CompensationRecord,
    CompensationState,
    WorkflowCheckpoint,
    WorkflowTransition,
)
from ryzhuk_os.durable import (
    AuthenticationError,
    PermanentError,
    PolicyError,
    RetryPolicy,
    TransientError,
    ValidationError,
    WorkflowEngine,
    WorkflowStore,
    allowed_targets,
    can_transition,
    is_terminal,
    is_transient,
    next_normative,
    normalize_status,
    replay,
    retry,
)
from ryzhuk_os.store import Store


class TestStateMachine(unittest.TestCase):
    def test_the_normative_path_advances_one_state_at_a_time(self):
        current: str | None = WorkOrderStatus.DRAFT.value
        for expected in (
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
            "released",
            "verified",
            "closed",
        ):
            current = next_normative(current or "")
            self.assertEqual(current, expected)
        self.assertIsNone(next_normative(WorkOrderStatus.CLOSED))

    def test_terminal_states_have_no_exit(self):
        for status in ("closed", "rejected", "cancelled", "failed", "quarantined"):
            self.assertTrue(is_terminal(status))
            self.assertEqual(allowed_targets(status), frozenset())

    def test_an_unknown_status_is_rejected(self):
        with self.assertRaises(ValidationError):
            normalize_status("not-a-status")

    def test_a_forward_step_is_allowed_but_a_skip_is_not(self):
        self.assertTrue(can_transition("draft", "clarified"))
        self.assertFalse(can_transition("draft", "scoped"))

    def test_alternative_states_enter_and_exit_only_from_their_points(self):
        self.assertTrue(can_transition("running", "retry_scheduled"))
        self.assertTrue(can_transition("retry_scheduled", "running"))
        self.assertTrue(can_transition("running", "compensating"))
        self.assertTrue(can_transition("compensating", "rolled_back"))
        self.assertTrue(can_transition("rolled_back", "planned"))
        self.assertTrue(can_transition("planned", "waiting_dependency"))
        self.assertTrue(can_transition("waiting_dependency", "planned"))
        self.assertFalse(can_transition("running", "waiting_input"))


class TestErrorClassification(unittest.TestCase):
    def test_transient_errors_are_retryable(self):
        self.assertTrue(is_transient(TransientError("too busy")))

    def test_permanent_errors_are_never_retried(self):
        self.assertFalse(is_transient(PermanentError("no")))
        self.assertFalse(is_transient(AuthenticationError("bad key")))
        self.assertFalse(is_transient(PolicyError("forbidden")))
        self.assertFalse(is_transient(ValidationError("bad input")))
        self.assertFalse(is_transient(RuntimeError("unknown")))


class TestRetryPolicy(unittest.TestCase):
    def test_backoff_grows_and_is_capped(self):
        policy = RetryPolicy(base_delay=0.1, max_delay=1.0, jitter=0.0)
        self.assertEqual(policy.delay_for(1), 0.1)
        self.assertEqual(policy.delay_for(2), 0.2)
        self.assertEqual(policy.delay_for(3), 0.4)
        self.assertEqual(policy.delay_for(10), 1.0)

    def test_a_transient_error_is_retried_until_success(self):
        attempts = []

        def flaky() -> str:
            attempts.append(1)
            if len(attempts) < 3:
                raise TransientError("still busy")
            return "done"

        sleeps: list[float] = []
        result = retry(
            flaky, RetryPolicy(max_attempts=3, jitter=0.0), sleep=sleeps.append
        )
        self.assertEqual(result, "done")
        self.assertEqual(len(attempts), 3)
        self.assertEqual(len(sleeps), 2)

    def test_a_permanent_error_is_not_retried(self):
        attempts = []

        def forbidden() -> str:
            attempts.append(1)
            raise PolicyError("not allowed")

        with self.assertRaises(PolicyError):
            retry(
                forbidden, RetryPolicy(max_attempts=5, jitter=0.0), sleep=lambda _: None
            )
        self.assertEqual(len(attempts), 1)

    def test_exhausted_retries_raise_the_last_transient_error(self):
        def always_busy() -> str:
            raise TransientError("never ready")

        with self.assertRaises(TransientError):
            retry(
                always_busy,
                RetryPolicy(max_attempts=4, jitter=0.0),
                sleep=lambda _: None,
            )


_id_counter = 0


def next_id() -> str:
    global _id_counter
    _id_counter += 1
    return str(_id_counter)


def make_order(status=WorkOrderStatus.DRAFT) -> WorkOrder:
    return WorkOrder(
        id="wo-durable",
        project_id="project-1",
        requesting_office=Office.DIRECTION,
        owning_office=Office.WEB,
        responsible_role="Engineer",
        objective="Ship a durable workflow",
        acceptance_criteria=("resumes after crash",),
        required_evidence=("test@1",),
        risk_level=RiskLevel.LOW,
        data_classification=DataClassification.INTERNAL,
        status=status,
    )


def transition(order_id: str, target: str, **kwargs) -> WorkflowTransition:
    defaults = dict(actor="Engineer", target_status=target)
    defaults.update(kwargs)
    return WorkflowTransition(id="t-" + next_id(), work_order_id=order_id, **defaults)


class TestWorkflowStore(unittest.TestCase):
    def setUp(self) -> None:
        self.path = Path(tempfile.mkdtemp()) / "hub.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)

    def test_checkpoint_round_trip_and_latest(self):
        store = self.store.workflow_store
        store.checkpoint(
            WorkflowCheckpoint(
                id="c-1", work_order_id="wo-1", status="running", position=1, revision=1
            )
        )
        store.checkpoint(
            WorkflowCheckpoint(
                id="c-2",
                work_order_id="wo-1",
                status="self_checked",
                position=2,
                revision=2,
            )
        )
        self.assertEqual(store.latest_checkpoint("wo-1").status, "self_checked")
        self.assertEqual([c.position for c in store.checkpoints("wo-1")], [1, 2])

    def test_concurrent_checkpoint_at_same_position_conflicts(self):
        store = self.store.workflow_store
        store.checkpoint(
            WorkflowCheckpoint(
                id="c-1", work_order_id="wo-1", status="running", position=1, revision=1
            )
        )
        with self.assertRaises(ContractConflict):
            store.checkpoint(
                WorkflowCheckpoint(
                    id="c-2",
                    work_order_id="wo-1",
                    status="running",
                    position=1,
                    revision=1,
                )
            )

    def test_a_checkpoint_survives_reopening_the_store(self):
        self.store.workflow_store.checkpoint(
            WorkflowCheckpoint(
                id="c-1", work_order_id="wo-1", status="running", position=1, revision=1
            )
        )
        self.store.close()
        reopened = Store(self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(
            reopened.workflow_store.latest_checkpoint("wo-1").status, "running"
        )

    def test_a_transition_is_deduplicated_by_idempotency_key(self):
        store = self.store.workflow_store
        first = transition("wo-1", "clarified", idempotency_key="key-1")
        store.record_transition(first)
        again = transition("wo-1", "clarified", idempotency_key="key-1")
        result = store.record_transition(again)
        self.assertEqual(result.id, first.id)
        self.assertEqual(len(store.transitions("wo-1")), 1)

    def test_the_queue_serves_highest_priority_first_then_fifo(self):
        store = self.store.workflow_store
        store.enqueue("wo-1", 1, {"n": 1})
        store.enqueue("wo-2", 5, {"n": 2})
        store.enqueue("wo-3", 5, {"n": 3})
        self.assertEqual(store.dequeue().work_order_id, "wo-2")
        self.assertEqual(store.dequeue().work_order_id, "wo-3")
        self.assertEqual(store.dequeue().work_order_id, "wo-1")

    def test_a_stale_dequeued_item_can_be_requeued(self):
        store = self.store.workflow_store
        item = store.enqueue("wo-1", 7, {"task": "resume"})
        dequeued = store.dequeue()
        self.assertEqual(dequeued.status, "dequeued")
        restored = store.requeue(item.id)
        self.assertIsNotNone(restored)
        self.assertEqual(restored.status, "pending")
        self.assertEqual(restored.priority, 7)
        self.assertEqual(store.dequeue().work_order_id, "wo-1")

    def test_a_dead_letter_moves_an_item_out_of_the_queue(self):
        store = self.store.workflow_store
        item = store.enqueue("wo-1", 1, {"n": 1})
        store.dequeue()
        store.dead_letter(item.id, "unprocessable")
        self.assertEqual(len(store.dead_letters()), 1)
        self.assertIsNone(store.dequeue())


class TestWorkflowEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.path = Path(tempfile.mkdtemp()) / "hub.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.engine = WorkflowEngine(self.store.workflow_store)

    def _advance(self, order: WorkOrder, targets: tuple[str, ...]) -> WorkOrder:
        for target in targets:
            order = self.engine.apply(order, transition(order.id, target))
        return order

    def test_applies_a_transition_and_checkpoints(self):
        order = self.engine.apply(make_order(), transition("wo-durable", "clarified"))
        self.assertEqual(order.status, WorkOrderStatus.CLARIFIED)
        self.assertEqual(order.revision, 1)
        self.assertEqual(
            self.store.workflow_store.latest_checkpoint("wo-durable").status,
            "clarified",
        )

    def test_an_invalid_transition_is_rejected(self):
        order = make_order()
        with self.assertRaises(PolicyError):
            self.engine.apply(order, transition(order.id, "running"))

    def test_release_requires_review_and_all_evidence(self):
        order = replace(
            make_order(status=WorkOrderStatus.HUMAN_APPROVAL), reviews=("review@1",)
        )
        with self.assertRaises(PolicyError):
            self.engine.apply(order, transition(order.id, "released"))
        released = self.engine.apply(
            order, transition(order.id, "released", evidence=("test@1",))
        )
        self.assertEqual(released.status, WorkOrderStatus.RELEASED)

    def test_a_terminal_transition_needs_a_reason(self):
        order = make_order()
        with self.assertRaises(PolicyError):
            self.engine.apply(order, transition(order.id, "cancelled"))
        cancelled = self.engine.apply(
            order, transition(order.id, "cancelled", reason="no longer needed")
        )
        self.assertEqual(cancelled.status, WorkOrderStatus.CANCELLED)

    def test_compensation_runs_undo_and_rolls_back(self):
        order = self._advance(
            make_order(),
            (
                "clarified",
                "scoped",
                "risk_assessed",
                "planned",
                "approved",
                "queued",
                "running",
            ),
        )
        self.store.workflow_store.save_compensation(
            CompensationRecord(
                id="comp-1",
                work_order_id=order.id,
                operation_id="deploy",
                undo_action="revert-deploy",
            )
        )
        undone: list[str] = []
        self.engine.register_compensation("deploy", lambda: undone.append("deploy"))
        compensating = self.engine.apply(order, transition(order.id, "compensating"))
        self.assertEqual(compensating.status, WorkOrderStatus.COMPENSATING)
        rolled_back = self.engine.compensate(compensating)
        self.assertEqual(rolled_back.status, WorkOrderStatus.ROLLED_BACK)
        self.assertEqual(undone, ["deploy"])
        self.assertEqual(self.store.workflow_store.pending_compensations(order.id), [])

    def test_replay_rebuilds_the_status_deterministically(self):
        order = self._advance(make_order(), ("clarified", "scoped", "risk_assessed"))
        self.assertEqual(order.status, WorkOrderStatus.RISK_ASSESSED)
        self.assertEqual(
            replay(self.store.workflow_store, order.id, "draft"), "risk_assessed"
        )

    def test_a_transition_emits_a_domain_event(self):
        order = self.engine.apply(make_order(), transition("wo-durable", "clarified"))
        events = self.store.workflow_store.events(correlation_id=order.id)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, "ryzhukos.workflow.transitioned.v1")
        self.assertEqual(events[0].data["targetStatus"], "clarified")


class TestCrashRecovery(unittest.TestCase):
    def test_a_workflow_resumes_after_a_process_crash(self):
        path = Path(tempfile.mkdtemp()) / "hub.sqlite3"
        store = Store(path)
        engine = WorkflowEngine(store.workflow_store)
        order = make_order()
        for target in (
            "clarified",
            "scoped",
            "risk_assessed",
            "planned",
            "approved",
            "queued",
            "running",
        ):
            order = engine.apply(order, transition(order.id, target))
        self.assertEqual(order.status, WorkOrderStatus.RUNNING)
        store.close()  # il processo "crasha" qui

        reopened = Store(path)
        try:
            engine2 = WorkflowEngine(reopened.workflow_store)
            restored = engine2.restore(order.id)
            self.assertIsNotNone(restored)
            self.assertEqual(restored.status, WorkOrderStatus.RUNNING)
            resumed = engine2.apply(restored, transition(order.id, "self_checked"))
            self.assertEqual(resumed.status, WorkOrderStatus.SELF_CHECKED)
            self.assertEqual(
                replay(reopened.workflow_store, order.id, "draft"), "self_checked"
            )
        finally:
            reopened.close()


if __name__ == "__main__":
    unittest.main()
