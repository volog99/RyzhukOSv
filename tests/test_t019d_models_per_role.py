"""T-019d — Modelli per ruolo nelle missioni (`docs/10_NEXT_TASKS_FOR_CLINE.md`,
sezione T-019d, 2026-09-28): `POST /models/chat` funziona senza dover creare a
mano un agente in Ryzhuk OS per ogni ruolo di missione.

Un test per requisito/criterio:
- requisito 1 (`model` del catalogo dei provider, chiave dal vault, 424 se
  manca - mai un ripiego silenzioso): `TestCatalogModelResolution`,
  `TestCatalogModelHttpRoundTrip`.
- requisito 2 (ruolo di missione senza agente -> ruolo della squadra locale
  via `local_team.choose_for_role`): `TestMissionRoleToTeamRole`,
  `TestTeamRoleHttpRoundTrip`.
- requisito 3 (la mappa e' configurazione, E-14, effetto immediato):
  `TestMissionRoleMapIsData`.
- requisito 4 (`resolved_by` nella risposta): coperto dentro i round-trip HTTP
  e da `TestFindAgentForChatPriority`.
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_t019a_models_chat import (
    FakeOllama,
    FakeOpenAICompat,
    ModelsChatCase,
)  # noqa: E402

from ryzhuk_os import (
    assistant_adapter,
    local_model_profile,
    local_team,
    providers,
)  # noqa: E402
from ryzhuk_os.store import Store  # noqa: E402


def _store() -> Store:
    return Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")


def _team_dest() -> Path:
    dest = Path(tempfile.mkdtemp()) / "local_models"
    all_tags = {entry["ollama_tag"] for entry in local_team.INITIAL_TEAM}
    local_team.sync_initial_team_profiles(dest_dir=dest, installed_tags=all_tags)
    return dest


# `ServerCase` (in `test_ryzhuk_os.py`) tiene UN SOLO `STORE` per l'intero
# processo dei test (il modulo `ryzhuk_os.server` e' importato una volta
# sola, `setUpClass` successivi non lo ricaricano): righe aggiunte da questo o
# da un altro file di test restano visibili ai test seguenti. Ogni test qui
# che deve partire da "nessuna chiave per <provider>" o "nessun agente con
# ruolo <role>" pulisce prima quello specifico stato, invece di assumerlo -
# stesso principio di isolamento, mai una nuova infrastruttura di test.
def _clear_credentials(store, provider: str) -> None:
    for row in store.credentials():
        if row["provider"] == provider:
            store.delete_credential(row["id"])


def _clear_agents_with_role(store, role: str) -> None:
    for agent in store.agents():
        if (agent.get("role") or "") == role:
            store.delete_agent(agent["id"])


# ---------------------------------------------- requisito 1: modello del catalogo


class TestCatalogModelResolution(ModelsChatCase):
    """`find_agent_for_chat` col nuovo ramo "catalog" (requisito 1), livello
    di modulo puro - nessun server HTTP, nessuna rete."""

    def test_paid_provider_with_key_resolves_via_catalog(self):
        store = self.server_module.STORE
        _clear_credentials(store, "deepseek")
        cred = store.add_credential("deepseek", "test", "sk-deepseek-test")
        self.addCleanup(store.delete_credential, cred["id"])
        agent, resolved_by = assistant_adapter.find_agent_for_chat(
            store, "deepseek/deepseek-v4-pro", ""
        )
        self.assertEqual(resolved_by, "catalog")
        self.assertEqual(agent["provider"], "deepseek")
        self.assertEqual(agent["model"], "deepseek-v4-pro")
        self.assertEqual(agent["credentialId"], cred["id"])

    def test_paid_provider_without_key_raises_model_key_missing(self):
        store = self.server_module.STORE
        _clear_credentials(store, "deepseek")
        with self.assertRaises(assistant_adapter.ModelKeyMissing) as ctx:
            assistant_adapter.find_agent_for_chat(store, "deepseek/deepseek-v4-pro", "")
        self.assertEqual(ctx.exception.code, "model.key_missing")
        self.assertEqual(ctx.exception.provider, "deepseek")

    def test_ollama_catalog_model_needs_no_key(self):
        store = self.server_module.STORE
        agent, resolved_by = assistant_adapter.find_agent_for_chat(
            store, "ollama/qwen3.5:9b", ""
        )
        self.assertEqual(resolved_by, "catalog")
        self.assertEqual(agent["provider"], "ollama")
        self.assertEqual(agent["model"], "qwen3.5:9b")
        self.assertEqual(agent["credentialId"], "")

    def test_model_id_not_in_provider_catalog_is_not_a_catalog_model(self):
        store = self.server_module.STORE
        cred = store.add_credential("deepseek", "test", "sk-deepseek-test")
        self.addCleanup(store.delete_credential, cred["id"])
        agent, resolved_by = assistant_adapter.find_agent_for_chat(
            store, "deepseek/modello-inventato", ""
        )
        self.assertEqual((agent, resolved_by), (None, ""))

    def test_agent_id_never_looks_like_a_catalog_model(self):
        # Un id di agente reale (uuid4().hex) non contiene mai '/': nessuna
        # ambiguita' col ramo "catalog".
        store = self.server_module.STORE
        agent = store.add_agent(
            name="Locale", kind="api", provider="ollama", model="llama3"
        )
        found, resolved_by = assistant_adapter.find_agent_for_chat(
            store, agent["id"], ""
        )
        self.assertEqual(resolved_by, "agent")
        self.assertEqual(found["id"], agent["id"])


class TestCatalogModelHttpRoundTrip(ModelsChatCase):
    """Requisito 1 e 4, andata e ritorno HTTP reali."""

    def test_key_missing_is_424_with_stable_code(self):
        _clear_credentials(self.server_module.STORE, "deepseek")
        status, body = self.chat(
            {
                "messages": [{"role": "user", "content": "ciao"}],
                "model": "deepseek/deepseek-v4-pro",
                "mission_id": "missione-catalogo-1",
            }
        )
        self.assertEqual(status, 424, body)
        self.assertEqual(body["code"], "model.key_missing")
        self.assertIn("error", body)

    def test_key_present_full_round_trip_with_resolved_by(self):
        fake = FakeOpenAICompat(
            [
                {
                    "choices": [{"delta": {"content": "ciao"}}],
                    "usage": {"prompt_tokens": 3, "completion_tokens": 1},
                }
            ]
        )
        self.addCleanup(fake.stop)
        store = self.server_module.STORE
        cred = store.add_credential("deepseek", "test", "sk-deepseek-test")
        self.addCleanup(store.delete_credential, cred["id"])
        with mock.patch.dict(providers.DEFAULT_BASE, {"deepseek": fake.base}):
            status, body = self.chat(
                {
                    "messages": [{"role": "user", "content": "ciao"}],
                    "model": "deepseek/deepseek-v4-pro",
                    "mission_id": "missione-catalogo-2",
                }
            )
        self.assertEqual(status, 200, body)
        self.assertEqual(body["model"], "deepseek-v4-pro")
        self.assertEqual(body["resolved_by"], "catalog")


# ---------------------------------------------- requisito 2 e 3: ruolo di missione


class TestMissionRoleToTeamRole(ModelsChatCase):
    """`local_team.choose_for_mission_role`/`mission_role_map`, modulo puro."""

    def setUp(self):
        super().setUp()
        self.dest = _team_dest()

    def test_default_map_translates_executor_to_code(self):
        store = self.server_module.STORE
        choice = local_team.choose_for_mission_role(
            "executor", store=store, dest_dir=self.dest
        )
        self.assertIsNotNone(choice)
        self.assertEqual(choice.source, "local_profile")
        # priorita' piu' alta sul ruolo "code"
        self.assertEqual(choice.ollama_tag, "qwen3.5:9b")

    def test_default_map_translates_reviewer_and_planner_to_general(self):
        store = self.server_module.STORE
        for mission_role in ("reviewer", "planner"):
            choice = local_team.choose_for_mission_role(
                mission_role, store=store, dest_dir=self.dest
            )
            # priorita' piu' alta su "general"
            self.assertEqual(choice.ollama_tag, "qwen3.5:9b")

    def test_unmapped_mission_role_returns_none(self):
        store = self.server_module.STORE
        self.assertIsNone(
            local_team.choose_for_mission_role(
                "un-ruolo-mai-visto", store=store, dest_dir=self.dest
            )
        )

    def test_map_is_data_default_without_store(self):
        self.assertEqual(
            local_team.mission_role_map(None), local_team.DEFAULT_MISSION_ROLE_MAP
        )


class TestMissionRoleMapIsData(ModelsChatCase):
    """Requisito 3 (E-14): la mappa si legge dalla manopola, effetto immediato."""

    def setUp(self):
        super().setUp()
        self.dest = _team_dest()

    def test_custom_map_changes_the_chosen_team_role_immediately(self):
        store = self.server_module.STORE
        # Router: priorita' piu' alta e' qwen3.5:2b, diverso da
        # "code"/"general".
        store.set_setting("mappa_ruoli_missione", {"executor": "router"})
        choice = local_team.choose_for_mission_role(
            "executor", store=store, dest_dir=self.dest
        )
        self.assertEqual(choice.ollama_tag, "qwen3.5:2b")
        # Tolta la manopola, si torna subito al default.
        store.delete_setting("mappa_ruoli_missione")
        choice_again = local_team.choose_for_mission_role(
            "executor", store=store, dest_dir=self.dest
        )
        self.assertEqual(choice_again.ollama_tag, "qwen3.5:9b")

    def test_malformed_map_falls_back_to_default(self):
        store = self.server_module.STORE
        store.set_setting("mappa_ruoli_missione", "non-e-un-dizionario")
        self.assertEqual(
            local_team.mission_role_map(store), local_team.DEFAULT_MISSION_ROLE_MAP
        )
        store.set_setting("mappa_ruoli_missione", {})
        self.assertEqual(
            local_team.mission_role_map(store), local_team.DEFAULT_MISSION_ROLE_MAP
        )


class TestFindAgentForChatPriority(ModelsChatCase):
    """Requisito 4 (`resolved_by`) e l'ordine: agente configurato > catalogo >
    ruolo della squadra locale - mai un agente sintetico quando ne esiste gia'
    uno vero con lo stesso ruolo."""

    def setUp(self):
        super().setUp()
        self.dest = _team_dest()

    def test_configured_agent_with_role_wins_over_team_role(self):
        store = self.server_module.STORE
        _clear_agents_with_role(store, "executor")
        configured = store.add_agent(
            name="Executor a mano",
            kind="api",
            provider="ollama",
            model="llama3",
            role="executor",
        )
        self.addCleanup(store.delete_agent, configured["id"])
        with mock.patch.object(local_model_profile, "DEFAULT_ARCHIVE_DIR", self.dest):
            agent, resolved_by = assistant_adapter.find_agent_for_chat(
                store, "", "executor"
            )
        self.assertEqual(resolved_by, "agent")
        self.assertEqual(agent["id"], configured["id"])

    def test_no_agent_with_role_falls_back_to_team_role(self):
        store = self.server_module.STORE
        _clear_agents_with_role(store, "executor")
        with mock.patch.object(local_model_profile, "DEFAULT_ARCHIVE_DIR", self.dest):
            agent, resolved_by = assistant_adapter.find_agent_for_chat(
                store, "", "executor"
            )
        self.assertEqual(resolved_by, "team_role")
        self.assertEqual(agent["provider"], "ollama")
        self.assertEqual(agent["model"], "qwen3.5:9b")

    def test_role_not_in_mission_map_and_no_agent_is_unresolved(self):
        store = self.server_module.STORE
        _clear_agents_with_role(store, "un-ruolo-mai-visto")
        with mock.patch.object(local_model_profile, "DEFAULT_ARCHIVE_DIR", self.dest):
            agent, resolved_by = assistant_adapter.find_agent_for_chat(
                store, "", "un-ruolo-mai-visto"
            )
        self.assertEqual((agent, resolved_by), (None, ""))


class TestTeamRoleHttpRoundTrip(ModelsChatCase):
    """Requisito 2 e criterio "ruolo `executor` senza agenti -> modello del
    ruolo `code`", andata e ritorno HTTP reali con Ollama finto."""

    def test_executor_without_agents_is_served_by_the_code_team_role(self):
        fake = FakeOllama(
            [
                {
                    "message": {"role": "assistant", "content": "fatto"},
                    "done": True,
                    "prompt_eval_count": 4,
                    "eval_count": 2,
                }
            ]
        )
        self.addCleanup(fake.stop)
        dest = _team_dest()
        store = self.server_module.STORE
        _clear_agents_with_role(store, "executor")
        with (
            mock.patch.object(local_model_profile, "DEFAULT_ARCHIVE_DIR", dest),
            mock.patch.dict(providers.DEFAULT_BASE, {"ollama": fake.base}),
        ):
            status, body = self.chat(
                {
                    "messages": [{"role": "user", "content": "fai il lavoro"}],
                    "role": "executor",
                    "mission_id": "missione-team-role-1",
                    "budget_eur": 0,
                }
            )
        self.assertEqual(status, 200, body)
        self.assertEqual(body["model"], "qwen3.5:9b")
        self.assertEqual(body["resolved_by"], "team_role")
        self.assertEqual(body["cost_eur"], 0.0)


class TestRoleAgentUsableOnlyWithKey(ModelsChatCase):
    """ADR-122: un agente a pagamento con un ruolo di missione si usa solo se
    ha una chiave nel vault (propria o del provider); senza, si salta e la
    missione resta sul modello locale. Archivio proprio (`_store()`): lo STORE
    condiviso dei test contiene gia' chiavi DeepSeek di altri file."""

    def setUp(self):
        super().setUp()
        self.dest = _team_dest()
        self.store = _store()

    def _resolve(self, role: str = "executor"):
        with mock.patch.object(local_model_profile, "DEFAULT_ARCHIVE_DIR", self.dest):
            return assistant_adapter.find_agent_for_chat(self.store, "", role)

    def test_paid_agent_without_key_is_skipped_for_the_local_team(self):
        self.store.add_agent(
            name="Esecutore DeepSeek",
            provider="deepseek",
            model="deepseek-v4-pro",
            role="executor",
        )
        agent, resolved_by = self._resolve()
        self.assertEqual(resolved_by, "team_role")
        self.assertEqual(agent["provider"], "ollama")

    def test_paid_agent_uses_the_provider_key_as_soon_as_it_exists(self):
        configured = self.store.add_agent(
            name="Esecutore DeepSeek",
            provider="deepseek",
            model="deepseek-v4-pro",
            role="executor",
        )
        cred = self.store.add_credential(
            "deepseek", "chiave di prova", "sk-prova-mai-usata-000000000000"
        )
        agent, resolved_by = self._resolve()
        self.assertEqual(resolved_by, "agent")
        self.assertEqual(agent["id"], configured["id"])
        self.assertEqual(agent["credentialId"], cred["id"])

    def test_priority_and_disabled_agents(self):
        self.store.add_agent(
            name="Locale",
            provider="ollama",
            model="qwen3.5:9b",
            role="executor",
            params={"priority": 50},
        )
        paid = self.store.add_agent(
            name="Esecutore DeepSeek",
            provider="deepseek",
            model="deepseek-v4-pro",
            role="executor",
            params={"priority": 10},
        )
        self.store.add_credential(
            "deepseek", "chiave di prova", "sk-prova-mai-usata-000000000000"
        )
        agent, _ = self._resolve()
        self.assertEqual(agent["id"], paid["id"])

        self.store.update_agent(paid["id"], enabled=False)
        agent, resolved_by = self._resolve()
        self.assertEqual(resolved_by, "agent")
        self.assertEqual(agent["name"], "Locale")
