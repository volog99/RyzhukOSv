import unittest
from dataclasses import replace
from decimal import Decimal

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.work_order import DataClassification, RiskLevel
from ryzhuk_os.model_gateway import ROSTER, Gateway
from ryzhuk_os.model_routing import (
    FreePolicy,
    RouteRequest,
    price_per_1k,
    route,
    route_review,
)

ALL_READY = ("OpenAI", "Anthropic", "Google", "DeepSeek", "OpenRouter")


class TestRouteRequest(unittest.TestCase):
    def test_diversity_needs_the_author_provider(self):
        with self.assertRaises(ContractValidationError):
            RouteRequest(
                alias="independent-review",
                role="Verifier",
                require_diverse_provider=True,
            )

    def test_negative_budgets_are_rejected(self):
        with self.assertRaises(ContractValidationError):
            RouteRequest(alias="economy-fast", role="Triage", budget_usd=Decimal("-1"))

    def test_unknown_aliases_are_rejected(self):
        with self.assertRaises(ContractValidationError):
            RouteRequest(alias="premium", role="Triage")


class TestRouting(unittest.TestCase):
    def test_prefer_free_picks_the_free_router_for_economy(self):
        decision = route(
            RouteRequest(alias="economy-fast", role="Triage"), ready=ALL_READY
        )
        self.assertTrue(decision.free)
        self.assertEqual(decision.chosen_id, "openrouter/free")

    def test_paid_only_skips_the_free_router(self):
        decision = route(
            RouteRequest(
                alias="economy-fast", role="Triage", free_policy=FreePolicy.PAID_ONLY
            ),
            ready=ALL_READY,
        )
        self.assertFalse(decision.free)
        self.assertEqual(decision.chosen_id, "gpt-5.6-luna")

    def test_free_only_never_spends(self):
        decision = route(
            RouteRequest(
                alias="economy-fast",
                role="Classificazione",
                free_policy=FreePolicy.FREE_ONLY,
            ),
            ready=ALL_READY,
        )
        self.assertTrue(decision.free)
        self.assertEqual(decision.cost_tier, "free")

    def test_specific_free_limits_to_the_allowlisted_model(self):
        decision = route(
            RouteRequest(
                alias="economy-fast",
                role="Bozze",
                free_policy=FreePolicy.SPECIFIC_FREE,
                specific_free=("openrouter/free",),
            ),
            ready=ALL_READY,
        )
        self.assertEqual(decision.chosen_id, "openrouter/free")

    def test_economic_order_uses_the_cheapest_tier_first(self):
        decision = route(
            RouteRequest(
                alias="coding-strong", role="Backend", free_policy=FreePolicy.PAID_ONLY
            ),
            ready=ALL_READY,
        )
        self.assertEqual(decision.cost_tier, "standard")
        self.assertEqual(decision.chosen_id, "gpt-5.6-terra")

    def test_a_tight_budget_falls_back_to_the_free_router(self):
        decision = route(
            RouteRequest(
                alias="economy-fast", role="Triage", budget_usd=Decimal("0.05")
            ),
            ready=ALL_READY,
        )
        self.assertTrue(decision.free)
        self.assertEqual(decision.chosen_id, "openrouter/free")

    def test_no_silent_spend_when_budget_cannot_cover_paid(self):
        with self.assertRaises(ContractValidationError):
            route(
                RouteRequest(
                    alias="economy-fast",
                    role="Triage",
                    free_policy=FreePolicy.PAID_ONLY,
                    budget_usd=Decimal("0.05"),
                ),
                ready=ALL_READY,
            )

    def test_a_price_cap_that_excludes_everything_raises(self):
        """Un tetto che nessun modello a pagamento rispetta, con la politica
        che vieta i gratuiti, non trova candidati: meglio un errore che una
        spesa non autorizzata."""
        with self.assertRaises(ContractValidationError):
            route(
                RouteRequest(
                    alias="reasoning-premium",
                    role="Director",
                    max_price_per_1k=Decimal("4.00"),
                    free_policy=FreePolicy.PAID_ONLY,
                ),
                ready=ALL_READY,
            )

    def test_a_price_cap_can_still_be_satisfied_by_a_free_model(self):
        """Con i gratuiti ammessi, lo stesso tetto trova un candidato a costo
        zero invece di fallire: e' il motivo per cui il pool gratuito esiste."""
        decision = route(
            RouteRequest(
                alias="reasoning-premium",
                role="Director",
                max_price_per_1k=Decimal("4.00"),
            ),
            ready=ALL_READY,
        )
        self.assertTrue(decision.free)
        self.assertEqual(decision.chosen_id, "nvidia/nemotron-3-ultra-550b-a55b:free")

    def test_an_unready_provider_is_skipped(self):
        decision = route(
            RouteRequest(
                alias="coding-strong", role="Backend", free_policy=FreePolicy.PAID_ONLY
            ),
            ready=("Anthropic", "DeepSeek", "OpenRouter"),
        )
        self.assertEqual(decision.chosen_id, "claude-sonnet-5")

    def test_with_no_ready_provider_nothing_is_chosen(self):
        with self.assertRaises(ContractValidationError):
            route(RouteRequest(alias="economy-fast", role="Triage"), ready=())


class TestDiversity(unittest.TestCase):
    def test_the_reviewer_uses_a_different_provider_than_the_author(self):
        decision = route(
            RouteRequest(
                alias="independent-review",
                role="Independent Verifier",
                author_provider="Anthropic",
                require_diverse_provider=True,
            ),
            ready=ALL_READY,
        )
        self.assertTrue(decision.diverse_provider)
        self.assertNotEqual(decision.provider, "Anthropic")
        self.assertEqual(decision.chosen_id, "gemini-3.8-flash")

    def test_the_decision_explains_its_choice(self):
        decision = route(
            RouteRequest(alias="economy-fast", role="Triage"),
            ready=ALL_READY,
        )
        self.assertIn("economy-fast", decision.reason)
        self.assertIn("fascia free", decision.reason)


class TestPricingNominal(unittest.TestCase):
    def test_free_models_have_zero_price(self):
        free_entry = next(entry for entry in ROSTER if entry.free)
        self.assertEqual(price_per_1k(free_entry), Decimal("0"))

    def test_every_free_model_in_the_roster_has_zero_price(self):
        free_entries = [entry for entry in ROSTER if entry.free]
        self.assertGreater(
            len(free_entries), 1, "il pool gratuito non e' piu' solo il router"
        )
        for entry in free_entries:
            with self.subTest(model_id=entry.model_id):
                self.assertEqual(price_per_1k(entry), Decimal("0"))

    def test_premium_cost_more_than_economy(self):
        premium = next(entry for entry in ROSTER if entry.cost_tier == "premium")
        economy = next(entry for entry in ROSTER if entry.cost_tier == "economy")
        self.assertGreater(price_per_1k(premium), price_per_1k(economy))


class TestZdr(unittest.TestCase):
    def _gateway_with_zdr(self, model_id: str) -> Gateway:
        roster = tuple(
            replace(entry, zdr=True) if entry.model_id == model_id else entry
            for entry in ROSTER
        )
        return Gateway(roster=roster)

    def test_zdr_required_fails_closed_without_a_conforming_endpoint(self):
        with self.assertRaises(ContractValidationError) as context:
            route(
                RouteRequest(alias="economy-fast", role="Sensitive", zdr_required=True),
                ready=ALL_READY,
            )
        self.assertIn("ZDR", str(context.exception))

    def test_zdr_required_rejects_the_non_conforming_free_router(self):
        gateway = self._gateway_with_zdr("deepseek-flash")
        decision = route(
            RouteRequest(alias="economy-fast", role="Sensitive", zdr_required=True),
            gateway=gateway,
            ready=ALL_READY,
        )
        self.assertEqual(decision.chosen_id, "deepseek-flash")
        self.assertFalse(decision.free)

    def test_zdr_is_not_required_by_default(self):
        decision = route(
            RouteRequest(alias="economy-fast", role="Triage"), ready=ALL_READY
        )
        self.assertEqual(decision.chosen_id, "openrouter/free")


class TestRouteReview(unittest.TestCase):
    def test_the_reviewer_uses_a_provider_different_from_the_author(self):
        decision = route_review("Anthropic", ready=ALL_READY)
        self.assertTrue(decision.diverse_provider)
        self.assertNotEqual(decision.provider, "Anthropic")


if __name__ == "__main__":
    unittest.main()
