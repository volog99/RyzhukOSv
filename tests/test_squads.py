"""Controllo del listino quando si crea o modifica una squadra (S03)."""

from __future__ import annotations

import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.squad import Squad, SquadMember
from ryzhuk_os.squads import check_offered_models


def squad_with(provider: str, model: str) -> Squad:
    return Squad(
        id="stanza-1",
        lead_agent_id="agente-1",
        members=(SquadMember("agente-1", "capo-squadra", provider, model),),
    )


class TestCheckOfferedModels(unittest.TestCase):
    def test_a_listed_model_is_accepted(self):
        squad = squad_with("anthropic", "claude-sonnet-5")
        self.assertIs(check_offered_models(squad), squad)

    def test_a_model_outside_the_list_is_rejected(self):
        with self.assertRaisesRegex(
            ContractValidationError, "modello fuori catalogo per anthropic"
        ):
            check_offered_models(squad_with("anthropic", "claude-inventato-9"))

    def test_an_unknown_provider_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "servizio fuori catalogo"):
            check_offered_models(squad_with("servizio-inventato", "x"))

    def test_local_services_accept_the_models_on_the_machine(self):
        # Ollama e custom hanno un listino vuoto: i modelli sono quelli scaricati.
        for provider, model in (("ollama", "qwen3:8b"), ("custom", "lm-studio")):
            with self.subTest(provider=provider):
                check_offered_models(squad_with(provider, model))

    def test_litellm_services_without_a_list_are_accepted(self):
        for provider in ("azure", "bedrock", "vertex", "together", "cohere", "replicate"):
            with self.subTest(provider=provider):
                check_offered_models(squad_with(provider, "modello-del-servizio"))

    def test_a_litellm_service_with_a_list_still_checks_the_model(self):
        with self.assertRaisesRegex(ContractValidationError, "modello fuori catalogo per gemini"):
            check_offered_models(squad_with("gemini", "gemini-inventato"))


if __name__ == "__main__":
    unittest.main()
