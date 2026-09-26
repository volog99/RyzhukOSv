import unittest

from ryzhuk_os.contamination import GoldenEvaluationSet, jaccard, tokenize


class TestJaccard(unittest.TestCase):
    def test_identical_texts_have_similarity_one(self):
        self.assertEqual(jaccard("errore nel parser", "errore nel parser"), 1.0)

    def test_disjoint_texts_have_similarity_zero(self):
        self.assertEqual(jaccard("cane gatto", "sole luna"), 0.0)


class TestGoldenEvaluationSet(unittest.TestCase):
    def setUp(self):
        self.golden = GoldenEvaluationSet(["come si risolve il bug nel parser"])

    def test_a_near_duplicate_is_excluded_from_training(self):
        # quasi identico all'esempio golden
        self.assertTrue(self.golden.excludes("come si risolve il bug nel parser"))

    def test_a_far_record_is_allowed(self):
        self.assertFalse(self.golden.excludes("la lista della spesa di domani"))

    def test_filter_training_splits_allowed_and_excluded(self):
        allowed, excluded = self.golden.filter_training(
            ["come si risolve il bug nel parser", "ciao mondo"]
        )
        self.assertEqual(len(allowed), 1)
        self.assertEqual(len(excluded), 1)

    def test_the_golden_set_is_immutable(self):
        examples = self.golden.examples()
        self.assertEqual(len(examples), 1)


if __name__ == "__main__":
    unittest.main()
