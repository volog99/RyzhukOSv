import unittest

from ryzhuk_os.improvement_recommender import (
    proposal,
    recommend,
    requires_justification,
)


class TestImprovementRecommender(unittest.TestCase):
    def test_recommends_the_minimum_effective_intervention(self):
        # possibile sia prompt che adapter: il prompt vince (più in alto nella
        # scala)
        self.assertEqual(
            recommend("risposte sbagliate", ("prompt", "adapter")), "prompt"
        )

    def test_a_tool_fix_beats_everything(self):
        self.assertEqual(
            recommend("bug", ("tool_data_workflow", "full_finetune")),
            "tool_data_workflow",
        )

    def test_returns_none_when_no_fix_fits(self):
        self.assertIsNone(recommend("problema", ()))

    def test_weight_modifying_interventions_require_justification(self):
        self.assertTrue(requires_justification("adapter"))
        self.assertTrue(requires_justification("full_finetune"))
        self.assertFalse(requires_justification("prompt"))

    def test_a_weight_proposal_without_justification_is_refused(self):
        with self.assertRaises(ValueError):
            proposal(
                "p",
                "adapter",
                dataset="d",
                cost="c",
                risk="r",
                benchmark="b",
                rollback="rb",
                justified=False,
            )

    def test_a_justified_weight_proposal_is_accepted(self):
        result = proposal(
            "p",
            "adapter",
            dataset="d",
            cost="c",
            risk="r",
            benchmark="b",
            rollback="rb",
            justified=True,
        )
        self.assertEqual(result["technique"], "adapter")


if __name__ == "__main__":
    unittest.main()
