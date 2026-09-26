import unittest

from ryzhuk_os.model_evaluation import blocks_promotion, build_profile, compare


class TestModelEvaluation(unittest.TestCase):
    def test_compare_reports_gains_and_losses(self):
        result = compare(
            {"italiano": 0.8, "coding": 0.7},
            {"italiano": 0.9, "coding": 0.6},
        )
        self.assertEqual(result["gains"], {"italiano": 0.1})
        self.assertEqual(result["losses"], {"coding": -0.1})
        self.assertEqual(result["critical_regressions"], {})

    def test_a_critical_regression_blocks_promotion(self):
        result = compare({"acl": 0.9}, {"acl": 0.7})
        self.assertTrue(blocks_promotion(result))

    def test_a_non_critical_regression_does_not_block(self):
        result = compare({"latency": 0.9}, {"latency": 0.7})
        self.assertFalse(blocks_promotion(result))

    def test_a_strong_profile_recommends_autonomy(self):
        profile = build_profile("m1", {"italiano": 0.9, "coding": 0.9, "acl": 0.9})
        self.assertEqual(profile.recommended_autonomy, "autonomous")

    def test_a_weak_profile_reduces_autonomy(self):
        profile = build_profile("m2", {"italiano": 0.3, "coding": 0.2})
        self.assertEqual(profile.recommended_autonomy, "observer")

    def test_confidence_grows_with_evidence(self):
        few = build_profile("m1", {"italiano": 0.9})
        many = build_profile("m1", {f"b{i}": 0.9 for i in range(10)})
        self.assertLess(few.confidence, many.confidence)


if __name__ == "__main__":
    unittest.main()
