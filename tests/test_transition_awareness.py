import unittest

from ryzhuk_os.transition_awareness import (
    build_brief,
    create_transition_event,
    summarize,
)


class TestTransitionAwareness(unittest.TestCase):
    def test_a_stronger_model_reports_gains(self):
        brief = build_brief("s", "c", {"italiano": 0.8}, {"italiano": 0.9})
        self.assertEqual(brief.gains, {"italiano": 0.1})
        self.assertTrue(brief.compatible)

    def test_a_weaker_model_reports_losses(self):
        brief = build_brief("s", "c", {"italiano": 0.8}, {"italiano": 0.7})
        self.assertEqual(brief.losses, {"italiano": -0.1})

    def test_unmeasured_benchmarks_are_reported_as_uncertainty(self):
        brief = build_brief(
            "s", "c", {"italiano": 0.8, "coding": 0.7}, {"italiano": 0.9}
        )
        self.assertEqual(brief.uncertainty, {"coding": 0.7})

    def test_an_incompatible_transition_is_flagged(self):
        brief = build_brief("s", "c", {}, {}, tools_verified=False)
        self.assertFalse(brief.compatible)

    def test_a_transition_event_binds_the_two_artifacts(self):
        brief = build_brief("s", "c", {"italiano": 0.8}, {"italiano": 0.9})
        event = create_transition_event(brief)
        self.assertEqual(event.from_artifact_id, "s")
        self.assertEqual(event.to_artifact_id, "c")

    def test_the_summary_mentions_gains_losses_and_uncertainty(self):
        brief = build_brief(
            "s", "c", {"italiano": 0.8, "coding": 0.7}, {"italiano": 0.9}
        )
        text = summarize(brief)
        self.assertIn("guadagni", text)
        self.assertIn("incertezza", text)


if __name__ == "__main__":
    unittest.main()
