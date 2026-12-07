import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.dogfooding import (
    ChangeStage,
    approve,
    assert_safe_branch,
    assign_reviewer,
    create_branch,
    new_change,
    promote_to_staging,
    record_metrics,
    regressed,
    submit_review,
)


class TestDogfooding(unittest.TestCase):
    def test_a_change_goes_through_the_full_flow(self):
        change = new_change(
            "c-1", "ryzhukai.net", "feat/checkout", "add checkout", "author-a"
        )
        self.assertEqual(change.stage, ChangeStage.PROPOSED)
        change = assign_reviewer(create_branch(change), "reviewer-b")
        change = submit_review(change, "reviewer-b", True)
        change = promote_to_staging(change)
        change = record_metrics(change, {"p95": 2.0}, {"p95": 1.4})
        change = approve(change, "release-c")
        self.assertEqual(change.stage, ChangeStage.APPROVED)

    def test_reviewer_assignment_cannot_skip_branch_or_rewrite_finished_review(self):
        proposed = new_change("c-ordered", "p", "feat/x", "d", "a")
        with self.assertRaisesRegex(ContractValidationError, "branched"):
            assign_reviewer(proposed, "r")
        branched = assign_reviewer(create_branch(proposed), "r")
        reviewed = submit_review(branched, "r", True)
        with self.assertRaises(ContractValidationError):
            submit_review(reviewed, "r", True)
        with self.assertRaises(ContractValidationError):
            assign_reviewer(reviewed, "other")

    def test_a_protected_branch_is_refused(self):
        with self.assertRaises(ContractValidationError):
            assert_safe_branch("master")
        with self.assertRaises(ContractValidationError):
            new_change("c-2", "p", "main", "d", "a")

    def test_the_reviewer_must_differ_from_the_author(self):
        change = new_change("c-3", "p", "feat/x", "d", "same")
        with self.assertRaises(ContractValidationError):
            assign_reviewer(create_branch(change), "same")

    def test_only_the_assigned_reviewer_decides(self):
        change = assign_reviewer(
            create_branch(new_change("c-4", "p", "feat/x", "d", "a")), "reviewer-b"
        )
        with self.assertRaises(ContractValidationError):
            submit_review(change, "someone-else", True)

    def test_a_rejection_needs_a_reason(self):
        change = assign_reviewer(
            create_branch(new_change("c-5", "p", "feat/x", "d", "a")), "reviewer-b"
        )
        with self.assertRaises(ContractValidationError):
            submit_review(change, "reviewer-b", False)

    def test_staging_and_metrics_require_the_right_stage(self):
        change = new_change("c-6", "p", "feat/x", "d", "a")
        with self.assertRaises(ContractValidationError):
            promote_to_staging(change)
        reviewed = submit_review(assign_reviewer(create_branch(change), "r"), "r", True)
        with self.assertRaises(ContractValidationError):
            record_metrics(reviewed, {}, {})

    def test_the_approver_must_differ_from_the_author(self):
        change = new_change("c-7", "p", "feat/x", "d", "a")
        change = assign_reviewer(create_branch(change), "r")
        change = submit_review(change, "r", True)
        change = promote_to_staging(change)
        change = record_metrics(change, {"p95": 90}, {"p95": 70})
        with self.assertRaises(ContractValidationError):
            approve(change, "a")

    def test_a_regression_is_detected_from_thresholds(self):
        change = record_metrics(
            promote_to_staging(
                submit_review(
                    assign_reviewer(create_branch(new_change("c-8", "p", "feat/x", "d", "a")), "r"),
                    "r",
                    True,
                )
            ),
            {"p95": 2.0},
            {"p95": 2.5},
        )
        self.assertTrue(regressed(change, {"p95": 2.0}))
        self.assertFalse(regressed(change, {"p95": 3.0}))


if __name__ == "__main__":
    unittest.main()
