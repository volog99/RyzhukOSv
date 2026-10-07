"""T-012 (RFC-007): router local-first nel percorso reale.

Isola lo store in una cartella temporanea per ogni test (come
`tests/test_behavior_seed.py`): nessuna scrittura nel `data/` reale. I test
simulano Ollama sostituendo `providers.installed_models`/`providers.probe`,
mai una chiamata di rete vera.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ryzhuk_os import permissions, providers, router  # noqa: E402
from ryzhuk_os.contracts.codec import decode_contract  # noqa: E402
from ryzhuk_os.contracts.routing import RoutingDecisionRecord  # noqa: E402
from ryzhuk_os.hub import Hub  # noqa: E402
from ryzhuk_os.model_routing import CostMode  # noqa: E402
from ryzhuk_os.providers import ProviderError  # noqa: E402
from ryzhuk_os.store import Store  # noqa: E402


def _temp_store() -> Store:
    return Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")


class FakeProvider:
    """Sostituisce `providers.run`: registra chi e' stato chiamato davvero."""

    def __init__(self, reply=None, fail: str = ""):
        self.calls: list[dict] = []
        self.reply = reply or (lambda agent, messages: f"[{agent['name']}] ok")
        self.fail = fail

    def __call__(
        self,
        agent,
        secret,
        system,
        messages,
        on_chunk,
        cancelled=lambda: False,
        register=lambda _p: None,
    ):
        self.calls.append(
            {"provider": agent.get("provider"), "model": agent.get("model")}
        )
        if self.fail:
            raise ProviderError(self.fail)
        on_chunk(self.reply(agent, messages))
        return {"tokensIn": 3, "tokensOut": 4}


class RouterCase(unittest.TestCase):
    """Isola anche `providers.installed_models`: la macchina di questo incarico

    ha davvero Ollama acceso con `qwen3.5:9b` (per la prova reale), quindi ogni
    test qui usa una lista esplicita — mai quella vera — cosi' il risultato
    non dipende da cosa gira sul PC in quel momento.
    """

    def setUp(self):
        self.store = _temp_store()
        self.events: list[dict] = []
        self.hub = Hub(self.store, self.events.append)
        self.original_run = providers.run
        self.original_installed = providers.installed_models
        self.with_local_models()  # nessun modello locale, finche' un test non lo chiede

    def tearDown(self):
        providers.run = self.original_run
        providers.installed_models = self.original_installed

    def install(self, fake: FakeProvider) -> FakeProvider:
        providers.run = fake
        return fake

    def with_local_models(self, *names: str) -> None:
        providers.installed_models = lambda base="": list(names)

    def _credential(self, provider="deepseek") -> str:
        return self.store.add_credential(
            provider, "principale", "sk-segretissima12345"
        )["id"]

    def _router_agent(self) -> dict:
        return self.store.add_agent(
            name="Router",
            kind="api",
            provider="deepseek",
            model="deepseek-flash",
            role="router",
        )


class TestCostModeOf(RouterCase):
    def test_defaults_to_budget_protetto(self):
        self.assertEqual(router.cost_mode_of(self.store), CostMode.BUDGET_PROTETTO)

    def test_reads_the_governor_setting(self):
        self.store.set_setting("modalita_costi", "zero_budget")
        self.assertEqual(router.cost_mode_of(self.store), CostMode.ZERO_BUDGET)


class TestMenuIncludesLocal(RouterCase):
    """Criterio 1: con Ollama simulato acceso, il prompt contiene i modelli locali."""

    def test_installed_ollama_models_appear_in_the_prompt(self):
        self.with_local_models("qwen3.5:9b")
        prompt = router.compose_router_prompt(self.store)
        self.assertIn("qwen3.5:9b", prompt)

    def test_zero_budget_menu_never_lists_a_paid_model(self):
        self._credential("deepseek")
        self.with_local_models("qwen3.5:9b")
        prompt = router.compose_router_prompt(self.store, CostMode.ZERO_BUDGET)
        self.assertIn("qwen3.5:9b", prompt)
        self.assertNotIn("deepseek-v4-pro", prompt)
        self.assertNotIn("deepseek-flash", prompt)

    def test_zero_budget_menu_keeps_the_free_openrouter_models(self):
        self._credential("openrouter")
        prompt = router.compose_router_prompt(self.store, CostMode.ZERO_BUDGET)
        self.assertIn("openrouter/free", prompt)
        self.assertNotIn(
            "anthropic/claude-sonnet-5", prompt
        )  # a pagamento via OpenRouter


class TestValidTargetZeroBudget(RouterCase):
    """Criterio 2: ne' il menu ne' `_valid_target` ammettono un modello a pagamento."""

    def test_rejects_a_paid_model_even_with_a_real_credential(self):
        cred_id = self._credential("deepseek")
        target, why = router._valid_target(
            self.store,
            {"provider": "deepseek", "modello": "deepseek-flash", "chiave": cred_id},
            CostMode.ZERO_BUDGET,
        )
        self.assertIsNone(target)
        self.assertIn("zero_budget", why)

    def test_without_cost_mode_the_old_behaviour_is_unchanged(self):
        cred_id = self._credential("deepseek")
        target, why = router._valid_target(
            self.store,
            {"provider": "deepseek", "modello": "inesistente", "chiave": cred_id},
        )
        self.assertIsNone(target)
        self.assertIn("catalogo", why)

    def test_accepts_ollama_in_zero_budget(self):
        self.with_local_models("qwen3.5:9b")
        target, why = router._valid_target(
            self.store,
            {"provider": "ollama", "modello": "qwen3.5:9b"},
            CostMode.ZERO_BUDGET,
        )
        self.assertIsNotNone(target, why)
        self.assertEqual(target["provider"], "ollama")


class TestResolveModel(RouterCase):
    def test_budget_protetto_prefers_a_ready_local_model(self):
        self._credential("deepseek")
        self.with_local_models("qwen3.5:9b")
        resolved = router.resolve_model(self.store, CostMode.BUDGET_PROTETTO)
        self.assertEqual(resolved, ("ollama", "qwen3.5:9b", ""))

    def test_premium_ignores_local_models_regression(self):
        cred_id = self._credential("deepseek")
        self.with_local_models("qwen3.5:9b")
        resolved = router.resolve_model(self.store, CostMode.PREMIUM)
        self.assertEqual(resolved, ("deepseek", "deepseek-v4-pro", cred_id))

    def test_zero_budget_without_free_or_local_is_explicit(self):
        self._credential("deepseek")  # nessun modello gratuito su deepseek
        self.assertIsNone(router.resolve_model(self.store, CostMode.ZERO_BUDGET))

    def test_zero_budget_falls_back_to_a_free_openrouter_model(self):
        cred_id = self._credential("openrouter")
        resolved = router.resolve_model(self.store, CostMode.ZERO_BUDGET)
        self.assertEqual(resolved[0], "openrouter")
        self.assertTrue(router._is_free_model_id(resolved[1]))
        self.assertEqual(resolved[2], cred_id)


class TestDeterministicTarget(RouterCase):
    def test_zero_budget_without_candidates_is_an_explicit_error(self):
        self._credential("deepseek")
        target, why = router.deterministic_target(self.store, CostMode.ZERO_BUDGET)
        self.assertIsNone(target)
        self.assertIn("zero_budget", why)

    def test_budget_protetto_wraps_the_local_model(self):
        self.with_local_models("qwen3.5:9b")
        target, why = router.deterministic_target(self.store, CostMode.BUDGET_PROTETTO)
        self.assertEqual(why, "")
        self.assertEqual(target["provider"], "ollama")
        self.assertEqual(target["model"], "qwen3.5:9b")


class TestRouteEndToEnd(RouterCase):
    """Criterio 6: router locale muto -> ripiego deterministico, mai un modello
    a pagamento non consentito. Criterio 7: la decisione porta il contratto."""

    def test_silent_local_router_falls_back_to_the_local_model(self):
        self._credential("deepseek")
        self.with_local_models("qwen3.5:9b")
        self.store.set_setting("router_modello", "qwen3.5:9b")
        self.store.set_setting("modalita_costi", "budget_protetto")
        fake = self.install(FakeProvider())
        result = router.route(self.store, self.hub, "somma 2+2", self._router_agent())
        self.assertEqual(result["provider"], "ollama")
        self.assertEqual(result["model"], "qwen3.5:9b")
        self.assertEqual(result["label"], "locale · gratis")
        self.assertTrue(all(call["provider"] == "ollama" for call in fake.calls))
        decoded = decode_contract(result["routingDecision"])
        self.assertIsInstance(decoded, RoutingDecisionRecord)
        self.assertEqual(decoded.chosen, "ollama/qwen3.5:9b")

    def test_without_ever_saving_modalita_costi_the_fallback_is_unchanged_from_before_t012(
        self,
    ):
        """Chi non ha mai salvato «Modalita' costi» non vede cambiare il
        ripiego del router: il local-first parte dal primo salvataggio
        esplicito (vedi `router._route_fallback_cost_mode`)."""
        self._credential("deepseek")
        self.with_local_models("qwen3.5:9b")  # installato, ma non deve vincere
        self.install(FakeProvider(reply=lambda agent, m: "non so decidere"))
        result = router.route(
            self.store, self.hub, "fai qualcosa", self._router_agent()
        )
        self.assertEqual(result["provider"], "deepseek")
        self.assertEqual(result["model"], "deepseek-v4-pro")
        self.assertIn("scelta prudente", result["reason"])

    def test_zero_budget_never_reaches_a_paid_model_even_when_the_router_picks_one(
        self,
    ):
        cred_id = self._credential("deepseek")
        self.store.set_setting("modalita_costi", "zero_budget")

        def reply(agent, messages):
            return (
                '```hub\n{"provider": "deepseek", "modello": "deepseek-flash",'
                ' "chiave": "' + cred_id + '", "motivo": "veloce"}\n```'
            )

        fake = self.install(FakeProvider(reply=reply))
        result = router.route(
            self.store, self.hub, "un compito qualsiasi", self._router_agent()
        )
        # Nessuna chiamata e' mai arrivata a un modello a pagamento: ne' la
        # classificazione (bloccata dal Governor, zero_budget) ne' l'inoltro
        # (mai raggiunto). Un errore esplicito, non un blocco silenzioso.
        self.assertIn("error", result)
        self.assertFalse(any(call["provider"] == "deepseek" for call in fake.calls))


class TestAutoAgentUsesThePolicy(RouterCase):
    """Criterio 5: un agente `model="auto"` sceglie con la stessa politica."""

    def test_auto_agent_resolves_to_the_local_model(self):
        self.with_local_models("qwen3.5:9b")
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(
            name="Automatico", kind="api", provider="", model="auto"
        )
        job = self.hub.ask(
            agent, "", [{"role": "user", "content": [{"text": "ciao"}]}], "t1"
        )
        self.assertEqual(fake.calls[0]["provider"], "ollama")
        self.assertEqual(fake.calls[0]["model"], "qwen3.5:9b")
        self.assertEqual(job.text, "[Automatico] ok")

    def test_fixed_model_agent_is_unaffected(self):
        self._credential("deepseek")
        self.with_local_models("qwen3.5:9b")
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(
            name="Fisso", kind="api", provider="deepseek", model="deepseek-flash"
        )
        self.hub.ask(agent, "", [{"role": "user", "content": [{"text": "ciao"}]}], "t2")
        self.assertEqual(fake.calls[0]["provider"], "deepseek")
        self.assertEqual(fake.calls[0]["model"], "deepseek-flash")


class TestRoutingDecisionContract(unittest.TestCase):
    def test_round_trips_and_has_the_right_id_shape(self):
        record = RoutingDecisionRecord(
            chosen="ollama/qwen3.5:9b",
            reason="scelta prudente",
            candidates=("ollama/qwen3.5:9b",),
            cost_mode="budget_protetto",
            label="locale · gratis",
        )
        from ryzhuk_os.contracts.codec import encode_contract

        payload = encode_contract(record)
        self.assertEqual(payload["contractType"], "routing-decision")
        decoded = decode_contract(payload)
        self.assertEqual(decoded.chosen, record.chosen)


if __name__ == "__main__":
    unittest.main()
