"""T-018a1: `/api/models/route` e `/api/models/compare` (RFC-009 §3.4).

Parita' con una chiamata diretta a `model_routing.route()`; il budget esaurito
esclude il candidato (nessuna spesa silenziosa, gia' garantito da
`model_routing.py`, qui verificato sulla nuova rotta); `compare` avvolge
`model_evaluation.compare()` con un caso valido e uno non valido.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

from ryzhuk_os.model_evaluation import blocks_promotion, compare  # noqa: E402
from ryzhuk_os.model_gateway import Gateway  # noqa: E402
from ryzhuk_os.model_routing import (
    FreePolicy,
    RouteRequest,
    price_per_1k,
    route,
)  # noqa: E402

ALL_READY = ("OpenAI", "Anthropic", "Google", "DeepSeek", "OpenRouter")


class TestModelsRouteParity(ServerCase):
    def test_route_matches_a_direct_call_with_the_same_inputs(self):
        direct = route(
            RouteRequest(
                alias="economy-fast", role="Triage", free_policy=FreePolicy.PAID_ONLY
            ),
            ready=ALL_READY,
        )
        status, body = self.call(
            "POST",
            "/api/models/route",
            {
                "alias": "economy-fast",
                "role": "Triage",
                "freePolicy": "paid_only",
                "ready": list(ALL_READY),
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["selectedModel"], direct.chosen_id)
        self.assertEqual(body["reason"], direct.reason)
        self.assertEqual(
            body["fallbackModel"],
            direct.alternatives[0] if direct.alternatives else None,
        )
        gateway = Gateway(environ={})
        entry = next(
            e
            for e in gateway.candidates("economy-fast")
            if e.model_id == direct.chosen_id
        )
        self.assertEqual(body["expectedCost"], str(price_per_1k(entry)))

    def test_route_defaults_match_a_bare_direct_call_even_on_failure(self):
        """Nessun `ready`/gateway esplicito da nessuna delle due parti: stesso default,
        compreso il fallimento quando nessun provider risulta pronto (ambiente di prova
        senza chiavi): la rotta deve fallire esattamente come la chiamata diretta."""
        with self.assertRaises(Exception) as direct_error:
            route(RouteRequest(alias="economy-fast", role="Triage"))
        status, body = self.call(
            "POST", "/api/models/route", {"alias": "economy-fast", "role": "Triage"}
        )
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], str(direct_error.exception))

    def test_exhausted_budget_excludes_the_candidate(self):
        status, body = self.call(
            "POST",
            "/api/models/route",
            {
                "alias": "economy-fast",
                "role": "Triage",
                "freePolicy": "paid_only",
                "budgetUsd": "0",
                "ready": list(ALL_READY),
            },
        )
        self.assertEqual(status, 400)
        self.assertIn("error", body)

    def test_unknown_alias_is_a_client_error(self):
        status, body = self.call(
            "POST", "/api/models/route", {"alias": "not-an-alias", "role": "x"}
        )
        self.assertEqual(status, 400)
        self.assertIn("error", body)


class TestModelsCompare(ServerCase):
    def test_valid_input_matches_a_direct_call(self):
        direct = compare({"italiano": 0.8, "acl": 0.9}, {"italiano": 0.9, "acl": 0.7})
        status, body = self.call(
            "POST",
            "/api/models/compare",
            {
                "stable": {"italiano": 0.8, "acl": 0.9},
                "candidate": {"italiano": 0.9, "acl": 0.7},
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["gains"], direct["gains"])
        self.assertEqual(body["losses"], direct["losses"])
        self.assertEqual(body["critical_regressions"], direct["critical_regressions"])
        self.assertEqual(body["blocksPromotion"], blocks_promotion(direct))
        self.assertTrue(body["blocksPromotion"])

    def test_invalid_input_is_a_client_error(self):
        status, body = self.call(
            "POST",
            "/api/models/compare",
            {"stable": "not-a-dict", "candidate": {"x": 0.5}},
        )
        self.assertEqual(status, 400)
        self.assertIn("error", body)


if __name__ == "__main__":
    unittest.main()
