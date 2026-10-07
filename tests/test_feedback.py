import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.feedback import Feedback, FeedbackStore


class TestFeedback(unittest.TestCase):
    def setUp(self):
        self.store = FeedbackStore()

    def test_a_quick_label_is_valid(self):
        self.store.add(Feedback(id="f1", label="correct", target_ref="agent:a"))

    def test_an_unknown_label_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            Feedback(id="f1", label="strano", target_ref="agent:a")

    def test_withdraw_marks_not_deletes(self):
        self.store.add(Feedback(id="f1", label="correct", target_ref="agent:a"))
        self.store.withdraw("f1")
        self.assertEqual(self.store.active(), ())

    def test_revision_chain_follows_parent(self):
        self.store.add(Feedback(id="f1", label="correct", target_ref="agent:a"))
        self.store.add(
            Feedback(id="f2", label="wrong", target_ref="agent:a", parent_id="f1")
        )
        chain = self.store.chain("f2")
        self.assertEqual([f.id for f in chain], ["f2", "f1"])

    def test_ab_choice_records_the_preferred_version(self):
        self.store.add(
            Feedback(
                id="f1", label="ab_choice", target_ref="answer", preferred="versione_b"
            )
        )
        self.assertEqual(self.store.chain("f1")[0].preferred, "versione_b")


if __name__ == "__main__":
    unittest.main()
