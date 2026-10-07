"""T-011a criterio 2, 3, 4 (regressione), 5, 6: modalita' costi e profilo locale."""

import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.local_catalog_sync import local_catalog_entries
from ryzhuk_os.model_gateway import ROSTER, Gateway
from ryzhuk_os.model_routing import CostMode, FreePolicy, RouteRequest, route

ALL_READY = ("OpenAI", "Anthropic", "Google", "DeepSeek", "OpenRouter", "Ollama")


def _gateway_with_local(vram_gb=None):
    local = local_catalog_entries(
        [{"name": "qwen3.5:9b", "size": 6 * 1024**3}],
        {"qwen3.5:9b": ("balanced-general",)},
        vram_gb=vram_gb,
    )
    return Gateway(roster=(*ROSTER, *local))


class TestZeroBudget(unittest.TestCase):
    def test_never_returns_a_paid_model(self):
        gateway = _gateway_with_local()
        decision = route(
            RouteRequest(
                alias="balanced-general", role="Backend", cost_mode=CostMode.ZERO_BUDGET
            ),
            gateway=gateway,
            ready=ALL_READY,
        )
        self.assertTrue(decision.free)

    def test_explicit_error_without_any_free_model(self):
        gateway = Gateway(roster=tuple(e for e in ROSTER if not e.free))
        with self.assertRaises(ContractValidationError):
            route(
                RouteRequest(
                    alias="reasoning-premium",
                    role="Director",
                    cost_mode=CostMode.ZERO_BUDGET,
                ),
                gateway=gateway,
                ready=ALL_READY,
            )


class TestBudgetProtetto(unittest.TestCase):
    def test_local_model_wins_over_other_free_models_at_equal_capability(self):
        gateway = _gateway_with_local()
        decision = route(
            RouteRequest(
                alias="balanced-general",
                role="Backend",
                cost_mode=CostMode.BUDGET_PROTETTO,
            ),
            gateway=gateway,
            ready=ALL_READY,
        )
        self.assertEqual(decision.provider, "Ollama")
        self.assertEqual(decision.chosen_id, "qwen3.5:9b")

    def test_is_the_default_cost_mode(self):
        request = RouteRequest(alias="balanced-general", role="Backend")
        self.assertEqual(request.cost_mode, CostMode.BUDGET_PROTETTO)


class TestPremiumIsUnchanged(unittest.TestCase):
    def test_premium_matches_the_pre_existing_decision(self):
        gateway = _gateway_with_local()
        decision = route(
            RouteRequest(
                alias="economy-fast", role="Triage", cost_mode=CostMode.PREMIUM
            ),
            gateway=gateway,
            ready=ALL_READY,
        )
        self.assertEqual(decision.chosen_id, "openrouter/free")

    def test_premium_does_not_prefer_the_local_model(self):
        gateway = _gateway_with_local()
        decision = route(
            RouteRequest(
                alias="balanced-general", role="Backend", cost_mode=CostMode.PREMIUM
            ),
            gateway=gateway,
            ready=ALL_READY,
        )
        self.assertNotEqual(decision.provider, "Ollama")


class TestFinalSettingIsLocalOnly(unittest.TestCase):
    def test_final_setting_purpose_only_reaches_local_models(self):
        gateway = _gateway_with_local()
        decision = route(
            RouteRequest(
                alias="balanced-general",
                role="Local Setter",
                purpose="final_setting",
                free_policy=FreePolicy.PREFER_FREE,
            ),
            gateway=gateway,
            ready=ALL_READY,
        )
        self.assertEqual(decision.provider, "Ollama")

    def test_final_setting_without_a_local_model_raises(self):
        gateway = Gateway(roster=ROSTER)
        with self.assertRaises(ContractValidationError):
            route(
                RouteRequest(
                    alias="balanced-general",
                    role="Local Setter",
                    purpose="final_setting",
                ),
                gateway=gateway,
                ready=ALL_READY,
            )


class TestVramWarning(unittest.TestCase):
    def test_warning_propagates_to_the_routing_decision(self):
        gateway = _gateway_with_local(vram_gb=4)  # 6 GB > 4 GB disponibili
        decision = route(
            RouteRequest(alias="balanced-general", role="Backend"),
            gateway=gateway,
            ready=ALL_READY,
        )
        self.assertEqual(decision.provider, "Ollama")
        self.assertTrue(decision.warning)

    def test_no_warning_when_the_model_fits(self):
        gateway = _gateway_with_local(vram_gb=8)
        decision = route(
            RouteRequest(alias="balanced-general", role="Backend"),
            gateway=gateway,
            ready=ALL_READY,
        )
        self.assertEqual(decision.warning, "")


if __name__ == "__main__":
    unittest.main()
