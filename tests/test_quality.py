import unittest

from ryzhuk_os.quality import (
    exact_duplicate_hashes,
    is_fragment,
    is_poisoned,
    score_record,
)


class TestQuality(unittest.TestCase):
    def test_a_perfect_record_scores_one(self):
        factors = {
            k: 1.0
            for k in (
                "provenance",
                "verification",
                "relevance",
                "completeness",
                "novelty",
                "authorization",
                "outcome",
            )
        }
        self.assertEqual(score_record(factors), 1.0)

    def test_an_empty_record_scores_zero(self):
        self.assertEqual(score_record({}), 0.0)

    def test_exact_duplicates_are_detected(self):
        hashes = exact_duplicate_hashes(["stesso", "stesso", "diverso"])
        self.assertEqual(len(hashes), 1)

    def test_fragments_are_detected(self):
        self.assertTrue(is_fragment("ciao", "ciao mondo"))

    def test_poisoning_is_detected(self):
        self.assertTrue(is_poisoned(secret=True))
        self.assertTrue(is_poisoned(contaminated_source=True))
        self.assertFalse(is_poisoned())


if __name__ == "__main__":
    unittest.main()
