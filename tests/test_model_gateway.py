import unittest

from agenthub.contracts.common import ContractValidationError
from agenthub.contracts.models import ModelLifecycle
from agenthub.guardrails import leaked_secrets
from agenthub.model_gateway import (
    CAPABILITY_ALIASES,
    ROSTER,
    CatalogEntry,
    Gateway,
    describe_run,
    missing_transparency_fields,
)


class TestGatewayKeys(unittest.TestCase):
    def test_without_keys_nothing_crashes_and_only_local_is_ready(self):
        gateway = Gateway(environ={})
        report = {item["provider"]: item for item in gateway.health()}
        self.assertFalse(report["OpenAI"]["ready"])
        self.assertFalse(report["OpenRouter"]["ready"])
        self.assertTrue(report["Ollama"]["ready"])
        self.assertEqual(gateway.ready_providers(), ("Ollama",))

    def test_a_present_key_makes_the_provider_ready(self):
        gateway = Gateway(environ={"OPENAI_API_KEY": "finta-chiave-di-prova-1234"})
        self.assertTrue(gateway.is_configured("OpenAI"))
        self.assertIn("OpenAI", gateway.ready_providers())

    def test_a_blank_key_is_not_a_key(self):
        gateway = Gateway(environ={"DEEPSEEK_API_KEY": "   "})
        self.assertFalse(gateway.is_configured("DeepSeek"))

    def test_an_unknown_provider_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            Gateway(environ={}).is_configured("Nonesiste")

    def test_health_never_exposes_the_key(self):
        secret = "sk-chiave-segreta-1234567890"
        gateway = Gateway(environ={"OPENAI_API_KEY": secret})
        self.assertEqual(leaked_secrets(gateway.health(), {"OPENAI_API_KEY": secret}), ())
        self.assertEqual(leaked_secrets(gateway.descriptors(), {"OPENAI_API_KEY": secret}), ())


class TestCatalog(unittest.TestCase):
    def test_the_roster_keeps_the_concrete_names_of_the_specification(self):
        names = {entry.model_id for entry in ROSTER}
        for model_id in (
            "gpt-6-astra",
            "gpt-5.6-sol",
            "gpt-5.6-terra",
            "gpt-5.6-luna",
            "claude-fable-5-1",
            "claude-opus-5",
            "claude-sonnet-5",
            "claude-haiku-4-5-20251001",
            "gemini-3.8-flash",
            "gemini-3.5-flash-lite",
            "gemini-3.1-pro-preview",
            "gemini-3-pro-image",
            "deepseek-v4-pro",
            "deepseek-flash",
            "openrouter/free",
        ):
            with self.subTest(model_id=model_id):
                self.assertIn(model_id, names)

    def test_descriptors_are_valid_contracts(self):
        descriptors = Gateway(environ={}).descriptors()
        self.assertEqual(len(descriptors), len(ROSTER))
        for descriptor in descriptors:
            self.assertTrue(descriptor.commercial_name)
            self.assertTrue(descriptor.model_id)
            self.assertEqual(descriptor.schema_version, "1.0")
            self.assertEqual(descriptor.source, "spec-2026-09-22")

    def test_preview_needs_an_explicit_opt_in(self):
        gateway = Gateway(environ={})
        selectable = [entry.model_id for entry in gateway.selectable()]
        self.assertNotIn("gemini-3.1-pro-preview", selectable)
        with_opt_in = [entry.model_id for entry in gateway.selectable(preview_opt_in=True)]
        self.assertIn("gemini-3.1-pro-preview", with_opt_in)

    def test_deprecated_and_unknown_stay_out_of_selection(self):
        roster = ROSTER + (
            CatalogEntry(
                provider="OpenAI",
                commercial_name="Vecchio",
                model_id="gpt-vecchio",
                capabilities=("economy-fast",),
                context_window=1000,
                cost_tier="economy",
                lifecycle=ModelLifecycle.DEPRECATED,
            ),
            CatalogEntry(
                provider="OpenAI",
                commercial_name="Ignoto",
                model_id="gpt-ignoto",
                capabilities=("economy-fast",),
                context_window=1000,
                cost_tier="economy",
                lifecycle=ModelLifecycle.UNKNOWN,
            ),
        )
        selectable = {entry.model_id for entry in Gateway(roster=roster, environ={}).selectable()}
        self.assertNotIn("gpt-vecchio", selectable)
        self.assertNotIn("gpt-ignoto", selectable)

    def test_free_models_declare_the_free_tier(self):
        with self.assertRaises(ContractValidationError):
            CatalogEntry(
                provider="OpenRouter",
                commercial_name="X",
                model_id="x/free",
                capabilities=("economy-fast",),
                context_window=1000,
                cost_tier="economy",
                free=True,
            )
        free_entry = next(entry for entry in ROSTER if entry.free)
        self.assertEqual(free_entry.cost_tier, "free")
        self.assertEqual(free_entry.model_id, "openrouter/free")

    def test_an_unknown_capability_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            CatalogEntry(
                provider="OpenAI",
                commercial_name="X",
                model_id="x",
                capabilities=("super-intelligenza",),
                context_window=1000,
                cost_tier="economy",
            )


class TestCandidates(unittest.TestCase):
    def test_every_alias_is_known(self):
        gateway = Gateway(environ={})
        for alias in CAPABILITY_ALIASES:
            with self.subTest(alias=alias):
                gateway.candidates(alias)

    def test_an_unknown_alias_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            Gateway(environ={}).candidates("premium")

    def test_candidates_follow_the_declared_order(self):
        candidates = Gateway(environ={}).candidates("coding-strong")
        self.assertEqual(
            [entry.model_id for entry in candidates],
            ["gpt-5.6-terra", "claude-sonnet-5", "deepseek-v4-pro", "gpt-6-astra"],
        )

    def test_the_free_router_is_the_last_economy_candidate(self):
        candidates = Gateway(environ={}).candidates("economy-fast")
        self.assertEqual(candidates[-1].model_id, "openrouter/free")

    def test_realtime_voice_has_no_model_in_the_initial_roster(self):
        self.assertEqual(Gateway(environ={}).candidates("realtime-voice"), ())

    def test_the_fallback_chain_starts_from_the_chosen_model(self):
        gateway = Gateway(environ={})
        chosen = gateway.candidates("coding-strong")[0]
        chain = gateway.fallback_chain(chosen)
        self.assertEqual(chain[0].model_id, chosen.model_id)
        self.assertGreater(len(chain), 1)
        self.assertGreater(len({entry.provider for entry in chain}), 1)


class TestTransparency(unittest.TestCase):
    def test_a_run_shows_provider_name_model_and_costs(self):
        entry = Gateway(environ={}).candidates("coding-strong")[0]
        record = describe_run(
            entry,
            role="Improvement Architect",
            alias="coding-strong",
            choice_reason="miglior eval sul ruolo",
            estimated_cost_usd="0.42",
            actual_cost_usd="0.37",
            fallbacks=("claude-sonnet-5",),
        )
        self.assertEqual(missing_transparency_fields(record), ())
        self.assertEqual(record["provider"], "OpenAI")
        self.assertEqual(record["commercialName"], "GPT-5.6 Terra")
        self.assertEqual(record["modelId"], "gpt-5.6-terra")
        self.assertEqual(record["fallbacks"], ["claude-sonnet-5"])

    def test_a_label_alone_is_not_enough(self):
        record = {"alias": "coding-strong", "choiceReason": "premium"}
        missing = missing_transparency_fields(record)
        self.assertIn("provider", missing)
        self.assertIn("commercialName", missing)
        self.assertIn("modelId", missing)

    def test_an_unknown_alias_is_rejected(self):
        entry = Gateway(environ={}).candidates("coding-strong")[0]
        with self.assertRaises(ContractValidationError):
            describe_run(entry, role="X", alias="premium", choice_reason="perche")

    def test_a_free_router_records_the_actual_model_id_separately(self):
        entry = next(item for item in ROSTER if item.model_id == "openrouter/free")
        record = describe_run(
            entry,
            role="Triage",
            alias="economy-fast",
            choice_reason="router gratuito",
            actual_model_id="mistralai/mistral-small",
        )
        self.assertEqual(record["modelId"], "openrouter/free")
        self.assertEqual(record["actualModelId"], "mistralai/mistral-small")


if __name__ == "__main__":
    unittest.main()
