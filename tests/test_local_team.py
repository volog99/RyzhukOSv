"""T-042 — un test per ciascun requisito/criterio (RFC-011 §3.3-§3.5, ADR-096).

I test usano Ollama finto (nessuna rete, nessun download di modelli dal cloud):
`ensure_vram_budget`/`configure_embedder` prendono i dati gia' pronti
(`loaded=`) o un embedder finto, mai una vera chiamata HTTP.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ryzhuk_os import embeddings, local_model_profile, local_team
from ryzhuk_os import providers as providers_module
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.knowledge import Knowledge
from ryzhuk_os.store import Store


def _dest() -> Path:
    return Path(tempfile.mkdtemp()) / "local_models"


def _store() -> Store:
    store = Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")
    return store


ALL_TAGS = {entry["ollama_tag"] for entry in local_team.INITIAL_TEAM}


# ---------------------------------------------------- requisito 1: profili iniziali


class TestInitialTeamProfiles(unittest.TestCase):
    def test_creates_one_profile_per_role_for_each_installed_model(self):
        dest = _dest()
        created = local_team.sync_initial_team_profiles(
            dest_dir=dest, installed_tags=ALL_TAGS
        )
        self.assertEqual(len(created), len(local_team.INITIAL_TEAM))
        coder = local_model_profile.get_profile("qwen2.5-coder-7b", dest)
        self.assertEqual(coder["roles"]["assigned"], ["code"])
        self.assertEqual(coder["limits"]["vram_max_gb"], 4.7)
        router_profile = local_model_profile.get_profile("qwen3.5-2b", dest)
        self.assertIn("router", router_profile["roles"]["assigned"])
        self.assertIn("local_setter", router_profile["roles"]["assigned"])
        # smistatore: think spento
        self.assertFalse(router_profile["generation"]["think"])
        self.assertEqual(router_profile["limits"]["keep_alive"], "30m")  # usato spesso
        # tutti i candidati restano "candidate" finche' T-043 non decide
        self.assertEqual(coder["quality"]["status"], "candidate")

    def test_only_installed_models_get_a_profile(self):
        dest = _dest()
        created = local_team.sync_initial_team_profiles(
            dest_dir=dest, installed_tags={"qwen3-embedding:0.6b"}
        )
        self.assertEqual(len(created), 1)
        self.assertIsNone(local_model_profile.get_profile("qwen3.5-9b", dest))
        self.assertIsNotNone(
            local_model_profile.get_profile("qwen3-embedding-0.6b", dest)
        )

    def test_idempotent_second_run_touches_nothing(self):
        dest = _dest()
        local_team.sync_initial_team_profiles(dest_dir=dest, installed_tags=ALL_TAGS)
        before = local_model_profile.get_profile("qwen3.5-9b", dest)
        # il proprietario cambia un campo a mano dal pannello (T-041)
        local_model_profile.save_profile(
            {**before, "generation": {**before["generation"], "temperature": 0.9}},
            dest_dir=dest,
        )
        edited = local_model_profile.get_profile("qwen3.5-9b", dest)
        again = local_team.sync_initial_team_profiles(
            dest_dir=dest, installed_tags=ALL_TAGS
        )
        self.assertEqual(again, [])  # nessun profilo ri-creato o sovrascritto
        self.assertEqual(local_model_profile.get_profile("qwen3.5-9b", dest), edited)


# ---------------------------------------------------- requisito 2: scelta per ruolo


class TestChooseForRole(unittest.TestCase):
    def setUp(self):
        self.dest = _dest()
        local_team.sync_initial_team_profiles(
            dest_dir=self.dest, installed_tags=ALL_TAGS
        )

    def test_code_task_picks_highest_priority_code_role_model(self):
        choice = local_team.choose_for_role("code", dest_dir=self.dest)
        self.assertEqual(choice.source, "local_profile")
        # qwen3.5:9b ha priorita' 3 sul ruolo code (RFC-011 §3.3, "in ordine di
        # prova")
        self.assertEqual(choice.ollama_tag, "qwen3.5:9b")

    def test_search_task_picks_embedding_model(self):
        choice = local_team.choose_for_role("embedding", dest_dir=self.dest)
        self.assertEqual(choice.ollama_tag, "qwen3-embedding:0.6b")
        self.assertEqual(choice.source, "local_profile")

    def test_dispatch_task_picks_router_role_model(self):
        choice = local_team.choose_for_role("router", dest_dir=self.dest)
        self.assertEqual(choice.ollama_tag, "qwen3.5:2b")

    def test_disabled_model_is_skipped_for_its_role(self):
        coder = local_model_profile.get_profile("qwen2.5-coder-7b", self.dest)
        local_model_profile.save_profile(
            {**coder, "enabled": False}, dest_dir=self.dest
        )
        choice = local_team.choose_for_role("code", dest_dir=self.dest)
        self.assertNotEqual(choice.ollama_tag, "qwen2.5-coder:7b")

    def test_no_local_candidate_uses_profile_fallback_chain(self):
        dest = _dest()
        local_team.sync_initial_team_profiles(
            dest_dir=dest, installed_tags={"qwen3.5:2b"}
        )
        profile = local_model_profile.get_profile("qwen3.5-2b", dest)
        local_model_profile.save_profile(
            {
                **profile,
                "rules": {**profile.get("rules", {}), "fallback_chain": ["archivist"]},
            },
            dest_dir=dest,
        )
        choice = local_team.choose_for_role("archivist", dest_dir=dest)
        self.assertEqual(choice.source, "fallback_chain")
        self.assertEqual(choice.ollama_tag, "qwen3.5:2b")

    def test_no_local_model_delegates_to_existing_model_router_not_a_new_one(self):
        """'niente secondo router': si chiama model_routing.route(), non una
        logica di scelta propria."""
        dest = _dest()  # archivio vuoto: nessun profilo per nessun ruolo
        with mock.patch.object(local_team.model_routing, "route") as fake_route:
            fake_route.side_effect = ContractValidationError("nessun candidato pronto")
            choice = local_team.choose_for_role("vision", dest_dir=dest, ready=())
        fake_route.assert_called_once()
        self.assertEqual(choice.source, "none")

    def test_role_with_no_local_model_and_no_alias_is_reported_not_guessed(self):
        dest = _dest()
        choice = local_team.choose_for_role("embedding", dest_dir=dest)
        self.assertEqual(choice.source, "none")
        self.assertIsNone(choice.ollama_tag)


# ---------------------------------------------------- requisito 3: budget VRAM


class TestVramBudget(unittest.TestCase):
    def test_within_budget_loads_without_unloading_anything(self):
        settings = {"vram_total_gb": 8, "vram_margin_gb": 0.5}
        decision = local_team.ensure_vram_budget(
            2.0,
            server_settings=settings,
            loaded=[{"name": "qwen3-embedding:0.6b", "size_vram": 0}],
        )
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.unloaded, ())

    def test_over_budget_unloads_least_recently_used_via_ollama_api(self):
        settings = {"vram_total_gb": 8, "vram_margin_gb": 0.5}  # tetto 7.5 GB
        loaded = [
            {
                "name": "gemma4:12b",
                "size_vram": 7 * 1024**3,
                "expires_at": "2026-09-28T10:00:00Z",
            },
        ]
        with mock.patch.object(local_team, "httpx") as fake_httpx:
            decision = local_team.ensure_vram_budget(
                4.7, server_settings=settings, loaded=loaded, base_url="http://x"
            )
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.unloaded, ("gemma4:12b",))
        fake_httpx.post.assert_called_once()
        _, kwargs = fake_httpx.post.call_args
        self.assertEqual(kwargs["json"], {"model": "gemma4:12b", "keep_alive": 0})

    def test_never_more_than_two_gb_of_partial_cpu_spill(self):
        settings = {"vram_total_gb": 8, "vram_margin_gb": 0.5}  # tetto 7.5 GB
        with mock.patch.object(local_team, "httpx"):
            decision = local_team.ensure_vram_budget(
                20.0,
                server_settings=settings,
                loaded=[],  # niente da scaricare, non entra comunque
            )
        self.assertFalse(decision.allowed)
        self.assertIn("scarico parziale", decision.reason)

    def test_unload_is_logged_in_the_signed_registry(self):
        store = _store()
        self.addCleanup(store.close)
        settings = {"vram_total_gb": 8, "vram_margin_gb": 0.5}
        loaded = [{"name": "gemma4:12b", "size_vram": 7 * 1024**3, "expires_at": "z"}]
        with mock.patch.object(local_team, "httpx"):
            local_team.ensure_vram_budget(
                4.7, server_settings=settings, loaded=loaded, store=store
            )
        entries = store.ledger.read(limit=5)
        self.assertTrue(
            any(e.get("action") == "local_team.vram_unload" for e in entries)
        )


# ---------------------------------------------------- requisito 4: embedding vero


class TestRealEmbedding(unittest.TestCase):
    def tearDown(self):
        embeddings.set_embedder(None)

    def test_configure_embedder_wires_the_embedding_role_profile_via_ollama(self):
        dest = _dest()
        local_team.sync_initial_team_profiles(
            dest_dir=dest, installed_tags={"qwen3-embedding:0.6b"}
        )
        store = _store()
        self.addCleanup(store.close)
        result = local_team.configure_embedder(
            store, dest_dir=dest, base_url="http://x:11434"
        )
        self.assertEqual(
            result,
            {
                "source": "local_profile",
                "provider": "ollama",
                "model": "qwen3-embedding:0.6b",
            },
        )
        self.assertEqual(embeddings.status()["provider"], "ollama")

    def test_manual_owner_choice_is_never_overridden(self):
        store = _store()
        self.addCleanup(store.close)
        store.set_setting("embedding_provider", "openai")
        dest = _dest()
        local_team.sync_initial_team_profiles(
            dest_dir=dest, installed_tags={"qwen3-embedding:0.6b"}
        )
        result = local_team.configure_embedder(store, dest_dir=dest)
        self.assertEqual(result["source"], "manual")

    def test_ollama_failure_falls_back_to_deterministic_and_is_never_silent(self):
        def _broken(_text):
            raise ConnectionError("Ollama non risponde")

        embeddings.set_embedder(_broken, provider="ollama")
        vector = embeddings.embed("prova di ricerca nella memoria")
        # il ripiego deterministico risponde comunque
        self.assertIsNotNone(vector)
        status = embeddings.status()
        self.assertFalse(status["ok"])
        self.assertIn("ollama", status["reason"])

    def test_reindex_is_explicit_and_never_automatic(self):
        store = _store()
        self.addCleanup(store.close)
        knowledge = Knowledge(store._db, store._lock, embed=lambda _t: [1.0, 0.0])
        knowledge.ingest("doc", "un testo qualunque per il test di reindicizzazione")
        # cambio l'embedder DOPO l'ingest: i vettori vecchi non si toccano da
        # soli
        knowledge.embed = lambda _t: [0.0, 1.0]
        before = knowledge._chunk_rows()
        self.assertTrue(before)
        result = knowledge.reindex()
        self.assertEqual(result["chunks"], len(before))
        self.assertEqual(result["reindexed"], len(before))


# ---------------------------------------------------- requisito 5: LoRA bf16 per qwen3_5


class TestQwen35RefusesQlora(unittest.TestCase):
    def test_qwen3_5_family_detected_regardless_of_separator(self):
        from ryzhuk_os.model_lab.contracts import is_qwen3_5_family

        self.assertTrue(is_qwen3_5_family("qwen3.5:2b"))
        self.assertTrue(is_qwen3_5_family("Qwen3_5-9B"))
        self.assertFalse(is_qwen3_5_family("qwen2.5-coder:7b"))
        self.assertFalse(is_qwen3_5_family("gemma4:12b"))

    def test_qlora_recipe_on_qwen3_5_base_is_rejected(self):
        from ryzhuk_os.model_lab.contracts import TrainingRecipe
        from ryzhuk_os.model_lab.service import ModelLabService

        lab = ModelLabService()
        lab.control_plane.create_candidate("qwen3.5-2b", "hash", "base")
        lab.register_dataset("ds", approved=True)
        with self.assertRaises(ContractValidationError) as ctx:
            lab.preflight(TrainingRecipe("r", "qlora", "qwen3.5-2b", "ds"))
        self.assertIn("ADR-096", str(ctx.exception))

    def test_lora_recipe_on_qwen3_5_base_is_allowed(self):
        from ryzhuk_os.model_lab.contracts import TrainingRecipe
        from ryzhuk_os.model_lab.service import ModelLabService

        lab = ModelLabService()
        lab.control_plane.create_candidate("qwen3.5-2b", "hash", "base")
        lab.register_dataset("ds", approved=True)
        result = lab.preflight(TrainingRecipe("r", "lora", "qwen3.5-2b", "ds"))
        self.assertTrue(result["ready"])

    def test_other_families_still_allow_qlora_as_today(self):
        from ryzhuk_os.model_lab.contracts import TrainingRecipe
        from ryzhuk_os.model_lab.service import ModelLabService

        lab = ModelLabService()
        lab.control_plane.create_candidate("qwen2.5-coder-7b", "hash", "base")
        lab.register_dataset("ds", approved=True)
        result = lab.preflight(TrainingRecipe("r", "qlora", "qwen2.5-coder-7b", "ds"))
        self.assertTrue(result["ready"])


if __name__ == "__main__":
    unittest.main()


class TestVramGuardInstalled(unittest.TestCase):
    """Requisito 3: il controllo scatta dal punto unico di invio a Ollama."""

    def setUp(self):
        self.addCleanup(setattr, providers_module, "BEFORE_OLLAMA_CALL", None)

    def _install(self, loaded, profile, allowed=True):
        patches = [
            mock.patch.object(local_team, "_ollama_ps", return_value=loaded),
            mock.patch.object(
                local_team.local_model_profile, "get_profile", return_value=profile
            ),
            mock.patch.object(
                local_team.local_model_profile, "get_server_settings", return_value={}
            ),
            mock.patch.object(
                local_team,
                "ensure_vram_budget",
                return_value=local_team.VramDecision(allowed, (), "motivo di prova"),
            ),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        local_team.install_vram_guard(store=None)
        return local_team.ensure_vram_budget

    def test_a_model_over_budget_is_refused_explicitly(self):
        ensure = self._install([], {"limits": {"vram_max_gb": 7.6}}, allowed=False)
        with self.assertRaises(providers_module.ProviderError) as ctx:
            providers_module.BEFORE_OLLAMA_CALL("gemma4:12b")
        self.assertIn("VRAM insufficiente", str(ctx.exception))
        ensure.assert_called_once()
        self.assertEqual(ensure.call_args.args[0], 7.6)

    def test_an_already_loaded_model_is_not_checked_again(self):
        ensure = self._install(
            [{"name": "qwen3.5:9b"}], {"limits": {"vram_max_gb": 6.6}}
        )
        providers_module.BEFORE_OLLAMA_CALL("qwen3.5:9b")
        ensure.assert_not_called()

    def test_a_profile_without_vram_passes(self):
        ensure = self._install([], {"limits": {}})
        providers_module.BEFORE_OLLAMA_CALL("qwen3.5:2b")
        ensure.assert_not_called()

    def test_ollama_call_goes_through_the_guard(self):
        seen = []
        providers_module.BEFORE_OLLAMA_CALL = seen.append
        with mock.patch.object(
            providers_module, "_open", side_effect=RuntimeError("stop")
        ):
            with self.assertRaises(RuntimeError):
                providers_module._ollama(
                    {"model": "qwen3.5:9b"},
                    "",
                    "",
                    [{"role": "user", "content": "ciao"}],
                    lambda _c: None,
                    lambda: False,
                )
        self.assertEqual(seen, ["qwen3.5:9b"])


class TestLocalTeamOnlyAtRealStartup(unittest.TestCase):
    """Importare il server (come fanno i test) non deve toccare Ollama, l'archivio
    dei profili o la VRAM reali: la squadra locale si attiva solo in `main()`."""

    def test_importing_the_server_does_not_activate_the_local_team(self):
        from ryzhuk_os import server

        self.assertFalse(server._LOCAL_TEAM_ACTIVE)
        self.assertIsNone(providers_module.BEFORE_OLLAMA_CALL)
        self.assertNotEqual(embeddings.status().get("provider"), "ollama")

    def test_start_local_team_wires_the_three_parts(self):
        from ryzhuk_os import server

        self.addCleanup(setattr, server, "_LOCAL_TEAM_ACTIVE", False)
        with (
            mock.patch.object(server.local_team, "sync_initial_team_profiles") as sync,
            mock.patch.object(server.local_team, "configure_embedder") as emb,
            mock.patch.object(server.local_team, "install_vram_guard") as guard,
            mock.patch.object(
                server.providers, "installed_models_detailed", return_value=[]
            ),
        ):
            server._start_local_team()
        sync.assert_called_once()
        emb.assert_called_once()
        guard.assert_called_once()
        self.assertTrue(server._LOCAL_TEAM_ACTIVE)
