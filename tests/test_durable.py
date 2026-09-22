import unittest

from agenthub.contracts.work_order import WorkOrderStatus
from agenthub.durable import (
    AuthenticationError,
    PermanentError,
    PolicyError,
    RetryPolicy,
    TransientError,
    ValidationError,
    allowed_targets,
    can_transition,
    is_terminal,
    is_transient,
    next_normative,
    normalize_status,
    retry,
)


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
        result = retry(flaky, RetryPolicy(max_attempts=3, jitter=0.0), sleep=sleeps.append)
        self.assertEqual(result, "done")
        self.assertEqual(len(attempts), 3)
        self.assertEqual(len(sleeps), 2)

    def test_a_permanent_error_is_not_retried(self):
        attempts = []

        def forbidden() -> str:
            attempts.append(1)
            raise PolicyError("not allowed")

        with self.assertRaises(PolicyError):
            retry(forbidden, RetryPolicy(max_attempts=5, jitter=0.0), sleep=lambda _: None)
        self.assertEqual(len(attempts), 1)

    def test_exhausted_retries_raise_the_last_transient_error(self):
        def always_busy() -> str:
            raise TransientError("never ready")

        with self.assertRaises(TransientError):
            retry(always_busy, RetryPolicy(max_attempts=4, jitter=0.0), sleep=lambda _: None)


if __name__ == "__main__":
    unittest.main()
