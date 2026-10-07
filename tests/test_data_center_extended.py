import unittest

from ryzhuk_os.data_center import DataCenter
from tests.test_ryzhuk_os import ServerCase


class TestDataCenterExtended(unittest.TestCase):
    def test_add_feedback(self):
        center = DataCenter()
        result = center.add_feedback("f1", "correct", "agent:a")
        self.assertEqual(result["label"], "correct")

    def test_revoke(self):
        center = DataCenter()
        result = center.revoke("s1")
        self.assertEqual(result, {"revoked": "s1"})
        self.assertEqual(center.state()["revokedCount"], 1)

    def test_score(self):
        center = DataCenter()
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
        self.assertEqual(center.score(factors)["score"], 1.0)

    def test_recommend(self):
        center = DataCenter()
        result = center.recommend("bug", ["prompt", "adapter"])
        self.assertEqual(result["recommendation"], "prompt")


class TestDataExtendedHttp(ServerCase):
    def test_feedback_and_recommend_routes(self):
        status, body = self.call(
            "POST",
            "/api/data/feedback",
            {"id": "f1", "label": "correct", "target": "agent:a"},
        )
        self.assertEqual(status, 200)
        status, body = self.call(
            "POST",
            "/api/data/recommend",
            {"problem": "bug", "fixes": ["prompt", "adapter"]},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["recommendation"], "prompt")


if __name__ == "__main__":
    unittest.main()
