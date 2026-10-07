"""Le rotte `/api/assistant-adapter/v1/<resto>` viste dall'HTTP reale (T-017/AS-5).

`test_assistant_adapter.py` verifica il modulo puro (`assistant_adapter.py`)
isolato; questo file verifica che `server.py` le colleghi correttamente:
autenticazione a token peer (mai quella del pannello), origine obbligatoria
sulle rotte che scrivono, `self_initiative` su /tasks che diventa una voce
dell'Owner Inbox, l'emergenza che blocca le scritture con 423, e l'audit
annotato davvero nel registro firmato."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

VALID_ORIGIN = {
    "X-Ryzhuk-Origin-Type": "owner_command",
    "X-Ryzhuk-Origin-Channel": "test",
    "X-Ryzhuk-Origin-Command-Id": "cmd-1",
}


class AdapterRouteCase(ServerCase):
    """`ServerCase` avvia il server reale; qui si aggiunge solo `adapter_call`,
    che parla Bearer + intestazioni di origine invece di `X-Hub-Token`."""

    def setUp(self) -> None:
        self.server_module._ensure_admin()

    def peer_token(self) -> str:
        return self.server_module.assistant_adapter.PEER_TOKEN

    def adapter_call(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        bearer: str | None = "__valid__",
        origin: dict | None = VALID_ORIGIN,
    ):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        if data:
            request.add_header("Content-Type", "application/json")
        if bearer == "__valid__":
            request.add_header("Authorization", "Bearer " + self.peer_token())
        elif bearer:
            request.add_header("Authorization", bearer)
        for name, value in (origin or {}).items():
            request.add_header(name, value)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read().decode("utf-8"))
            finally:
                error.close()


class TestAuth(AdapterRouteCase):
    def test_missing_bearer_is_rejected(self):
        status, body = self.adapter_call(
            "GET", "/api/assistant-adapter/v1/identity", bearer=None
        )
        self.assertEqual(status, 401)

    def test_wrong_bearer_is_rejected(self):
        status, body = self.adapter_call(
            "GET", "/api/assistant-adapter/v1/identity", bearer="Bearer sbagliato"
        )
        self.assertEqual(status, 401)

    def test_the_browser_session_token_is_never_accepted(self):
        status, body = self.call(
            "POST",
            "/api/users",
            {"username": "operatore_adattatore", "password": "pw", "role": "operator"},
        )
        self.assertEqual(status, 200)
        status, body = self.call(
            "POST",
            "/api/login",
            {"username": "operatore_adattatore", "password": "pw"},
            token=False,
        )
        self.assertEqual(status, 200)
        session = body["token"]
        status, body = self.adapter_call(
            "GET", "/api/assistant-adapter/v1/identity", bearer="Bearer " + session
        )
        self.assertEqual(status, 401)
        # E nemmeno il token del pannello (X-Hub-Token) stesso, come header
        # diverso.
        status, body = self.adapter_call(
            "GET",
            "/api/assistant-adapter/v1/identity",
            bearer="Bearer " + self.server_module.TOKEN,
        )
        self.assertEqual(status, 401)

    def test_the_right_peer_token_is_accepted(self):
        status, body = self.adapter_call("GET", "/api/assistant-adapter/v1/identity")
        self.assertEqual(status, 200)
        self.assertEqual(body["protocol"], "rz.integration.peer")


class TestIdentityStateGraph(AdapterRouteCase):
    def test_identity(self):
        status, body = self.adapter_call("GET", "/api/assistant-adapter/v1/identity")
        self.assertEqual(status, 200)
        self.assertEqual(body["protocolVersion"], "1.0")
        self.assertIn("state", body["capabilities"])

    def test_state(self):
        status, body = self.adapter_call("GET", "/api/assistant-adapter/v1/state")
        self.assertEqual(status, 200)
        self.assertFalse(body["mock"])
        self.assertIn(
            body["governorMode"], ("observer", "research", "sandbox", "autonomous")
        )
        self.assertIn("tasks", body)
        self.assertIn("tools", body)

    def test_state_reports_the_governor_mode_per_class_and_the_real_signals(self):
        status, body = self.adapter_call("GET", "/api/assistant-adapter/v1/state")
        self.assertEqual(status, 200)
        by_class = body["governorModeByClass"]
        self.assertEqual(set(by_class), {"g0", "g1", "g2", "g3", "g4"})
        for mode in by_class.values():
            self.assertIn(mode, ("observer", "research", "sandbox", "autonomous"))
        self.assertIn("telemetryOk", body["governorSignals"])
        self.assertIn("ledgerOk", body["governorSignals"])
        self.assertIn("verifierOk", body["governorSignals"])

    def test_state_emergency_lists_the_real_indicators(self):
        status, body = self.adapter_call("GET", "/api/assistant-adapter/v1/state")
        self.assertEqual(status, 200)
        indicators = body["emergency"]["indicators"]
        self.assertIn("securityKillSwitch", indicators)
        self.assertIn("computeKillSwitch", indicators)
        self.assertFalse(indicators["securityKillSwitch"]["active"])
        self.assertFalse(indicators["computeKillSwitch"]["active"])

    def test_graph_has_the_ryzhuk_os_node_and_no_unlabelled_mock(self):
        status, body = self.adapter_call("GET", "/api/assistant-adapter/v1/graph")
        self.assertEqual(status, 200)
        ids = {node["id"] for node in body["nodes"]}
        self.assertIn("ryzhuk_os", ids)
        self.assertTrue(all(node["mock"] is False for node in body["nodes"]))

    def test_read_only_routes_need_no_origin_headers(self):
        status, _body = self.adapter_call(
            "GET", "/api/assistant-adapter/v1/state", origin=None
        )
        self.assertEqual(status, 200)


class TestOriginRules(AdapterRouteCase):
    def test_missing_origin_headers_on_a_write_is_400(self):
        status, body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/tasks",
            {"office": "web", "title": "Titolo"},
            origin=None,
        )
        self.assertEqual(status, 400)

    def test_untrusted_content_on_a_write_is_403(self):
        status, body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/tasks",
            {"office": "web", "title": "Titolo"},
            origin={
                "X-Ryzhuk-Origin-Type": "untrusted_content",
                "X-Ryzhuk-Origin-Channel": "web",
                "X-Ryzhuk-Origin-Command-Id": "c1",
            },
        )
        self.assertEqual(status, 403)


class TestTasks(AdapterRouteCase):
    def test_owner_command_creates_the_task_for_real(self):
        status, body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/tasks",
            {
                "office": "web",
                "title": "Sistema il modulo pagamenti",
                "detail": "urgente",
            },
        )
        self.assertEqual(status, 201)
        task = self.server_module.STORE.task(body["task"]["id"])
        self.assertIsNotNone(task)
        self.assertTrue(task["detail"].startswith("[web]"))

    def test_unknown_office_is_400(self):
        status, body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/tasks",
            {"office": "inventato", "title": "Titolo"},
        )
        self.assertEqual(status, 400)

    def test_is_403_when_compiti_is_off(self):
        # B3: "compiti" e' ON di default, ma se il proprietario lo spegne per
        # l'agente sintetico, aprire un task nella coda smette di funzionare.
        # Il database e' condiviso da tutti i metodi di questa classe
        # (`ServerCase.setUpClass`): si ripristina il default a fine test,
        # altrimenti gli altri test della classe erediterebbero "off".
        self.addCleanup(self.server_module.STORE.delete_setting, "cap.compiti")
        self.server_module.STORE.set_setting("cap.compiti", "off")
        status, body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/tasks",
            {"office": "web", "title": "Titolo"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(body["capability"], "compiti")
        # Il diniego finisce nel registro firmato (requisito B3), non solo
        # nella risposta HTTP.
        last = self.server_module.STORE.ledger.read(limit=1)[0]
        self.assertEqual(last["action"], "permessi_assistant")
        self.assertIn("compiti", last["detail"])

    def test_self_initiative_goes_to_the_owner_inbox_instead_of_running(self):
        before = len(self.server_module.STORE.tasks())
        status, body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/tasks",
            {"office": "web", "title": "Proposta di iniziativa propria"},
            origin={
                "X-Ryzhuk-Origin-Type": "self_initiative",
                "X-Ryzhuk-Origin-Channel": "autonomous_loop",
                "X-Ryzhuk-Origin-Command-Id": "c2",
            },
        )
        self.assertEqual(status, 202)
        self.assertIn("id", body["inbox"])
        self.assertEqual(body["inbox"]["kind"], "approval")
        # Non deve essere stato eseguito: nessun task nuovo nella coda reale.
        self.assertEqual(len(self.server_module.STORE.tasks()), before)
        pending_ids = {
            item.id for item in self.server_module.cognitive_service.inbox.pending()
        }
        self.assertIn(body["inbox"]["id"], pending_ids)


class TestProposals(AdapterRouteCase):
    def test_a_proposal_is_created_but_never_applied(self):
        # B3: la rotta ora controlla la capacita' "codice" (OFF di default sia
        # a livello generale che per l'agente) - si alza il generale e si
        # accende l'override dell'agente sintetico prima di esercitare la
        # rotta (B2: l'effettivo e' il minimo dei due). Database condiviso
        # dalla classe: si ripristina a fine test.
        self.addCleanup(self.server_module.STORE.delete_setting, "cap.codice")
        self.server_module.STORE.set_setting("cap.codice", "on")
        self.server_module.permissions.set_assistant_levels(
            self.server_module.STORE, {"codice": "on"}
        )
        listing = self.server_module.selfedit.Editor(self.server_module.STORE).listing()
        target = next((p for p in listing if p.endswith("README.md")), listing[0])
        original = (self.server_module.selfedit.ROOT / target).read_text(
            encoding="utf-8"
        )
        # Una riga che compare una sola volta: la proposta richiede un testo
        # univoco, e la prima riga di un README puo' ripetersi (es. il titolo).
        first_line = next(
            line
            for line in original.splitlines()
            if line.strip() and original.count(line) == 1
        )
        status, body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/proposals",
            {
                "path": target,
                "search": first_line,
                "replace": first_line + " (proposto)",
                "why": "prova T-017",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(body["proposal"]["state"], "proposta")
        current = (self.server_module.selfedit.ROOT / target).read_text(
            encoding="utf-8"
        )
        # il file reale non e' stato toccato
        self.assertEqual(current, original)

    def test_is_403_when_codice_is_off(self):
        # "codice" e' OFF di default: senza concederlo, la rotta nega (B3).
        status, body = self.adapter_call(  # nessuna modifica di stato da ripristinare
            "POST",
            "/api/assistant-adapter/v1/proposals",
            {"path": "README.md", "search": "x", "replace": "y", "why": "prova"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(body["capability"], "codice")


class TestAudit(AdapterRouteCase):
    ENVELOPE = {
        "specversion": "1.0",
        "id": "evt-http-1",
        "source": "ryzhuk-assistant",
        "type": "ai.request.completed",
        "time": "2026-09-27T12:00:00Z",
        "subject": "assistant/core",
        "datacontenttype": "application/json",
        "dataschema": "rz.event.domain_event/1.0",
        # `type` inizia per "ai.": lo schema canonico impone `data.cost`.
        "data": {
            "note": "prova http",
            "cost": {
                "provider": "anthropic",
                "model": "claude-opus-5",
                "input_tokens": 120,
                "output_tokens": 340,
                "cached_tokens": 0,
                "price_window": "flat",
                "amount": "0.0042",
                "currency": "USD",
            },
        },
        "correlationid": "corr-http-1",
        "rzactortype": "ai",
        "rzactorid": "ryzhuk-assistant",
        "rzvisibility": "owner",
        "rzrisk": "low",
        "rzschemaversion": "1.1",
    }

    def test_a_valid_envelope_is_annotated_in_the_signed_ledger(self):
        status, body = self.adapter_call(
            "POST", "/api/assistant-adapter/v1/audit", self.ENVELOPE
        )
        self.assertEqual(status, 201)
        last = self.server_module.STORE.ledger.read(limit=1)[0]
        self.assertEqual(last["actorId"], "ryzhuk-assistant")

    def test_an_invalid_envelope_is_rejected(self):
        status, body = self.adapter_call(
            "POST", "/api/assistant-adapter/v1/audit", {"not": "an envelope"}
        )
        self.assertEqual(status, 400)


class TestModelsRouteAndContextBuild(AdapterRouteCase):
    """T-018a2 (RFC-009 §3.3/§3.4): le 2 nuove rotte dell'Adapter riusano la
    STESSA funzione della rotta generale - qui si verifica solo cio' che
    l'Adapter aggiunge (autenticazione peer, origine, emergenza), non la
    logica di routing/context gia' coperta da `test_model_router_routes.py`/
    `test_context_builder_routes.py`."""

    def _grant_instradare(self) -> None:
        # B3: models/route e context/build controllano ora "instradare" (OFF
        # di default sia a livello generale che per l'agente sintetico). Il
        # database e' condiviso da tutti i metodi della classe
        # (`ServerCase.setUpClass`): si ripristina a fine test.
        self.addCleanup(self.server_module.STORE.delete_setting, "cap.instradare")
        self.server_module.STORE.set_setting("cap.instradare", "on")
        self.server_module.permissions.set_assistant_levels(
            self.server_module.STORE, {"instradare": "on"}
        )

    def test_models_route_same_response_as_the_general_route(self):
        self._grant_instradare()
        payload = {
            "alias": "economy-fast",
            "role": "Triage",
            "ready": ["OpenAI", "Anthropic", "Google", "DeepSeek", "OpenRouter"],
        }
        general_status, general_body = self.call("POST", "/api/models/route", payload)
        self.assertEqual(general_status, 200)
        status, body = self.adapter_call(
            "POST", "/api/assistant-adapter/v1/models/route", payload
        )
        self.assertEqual(status, 200)
        self.assertEqual(body, general_body)

    def test_models_route_needs_the_peer_token(self):
        status, _body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/models/route",
            {"alias": "economy-fast", "role": "x"},
            bearer=None,
        )
        self.assertEqual(status, 401)

    def test_models_route_without_origin_is_400(self):
        status, _body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/models/route",
            {"alias": "economy-fast", "role": "x"},
            origin=None,
        )
        self.assertEqual(status, 400)

    def test_models_route_is_403_when_instradare_is_off(self):
        # B3: senza concedere "instradare" (OFF di default), la rotta nega -
        # e' la correzione del bug bloccante "nessuno applica i livelli".
        status, body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/models/route",
            {"alias": "economy-fast", "role": "x"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(body["capability"], "instradare")

    def test_context_build_is_403_when_instradare_is_off(self):
        status, body = self.adapter_call(
            "POST", "/api/assistant-adapter/v1/context/build", {"query": "prova"}
        )
        self.assertEqual(status, 403)
        self.assertEqual(body["capability"], "instradare")

    def test_context_build_same_response_shape_as_the_general_route(self):
        self._grant_instradare()
        status, body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/context/build",
            {"query": "come funziona il routing dei modelli?"},
        )
        self.assertEqual(status, 200)
        self.assertIn("id", body["run"])
        self.assertIn("token_budget", body["run"])

    def test_context_build_needs_the_peer_token(self):
        status, _body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/context/build",
            {"query": "prova"},
            bearer=None,
        )
        self.assertEqual(status, 401)

    def test_context_build_without_origin_is_400(self):
        status, _body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/context/build",
            {"query": "prova"},
            origin=None,
        )
        self.assertEqual(status, 400)


class TestSharedMemory(AdapterRouteCase):
    """T-018b3a (decisione del Director): l'assistente cerca e propone
    ricordi condivisi tramite l'Adapter - mai patch/delete/decide, sempre il
    curatore per una proposta."""

    def test_search_needs_the_peer_token(self):
        status, _body = self.adapter_call(
            "GET", "/api/assistant-adapter/v1/memory/search?q=prova", bearer=None
        )
        self.assertEqual(status, 401)

    def test_search_without_origin_is_400(self):
        status, _body = self.adapter_call(
            "GET", "/api/assistant-adapter/v1/memory/search?q=prova", origin=None
        )
        self.assertEqual(status, 400)

    def test_search_is_403_when_memoria_is_off(self):
        # "memoria" e' ON di default: qui il proprietario la spegne per
        # l'agente sintetico (B3 - anche una rotta GET viene controllata).
        # Database condiviso dalla classe: si ripristina a fine test.
        self.addCleanup(self.server_module.STORE.delete_setting, "cap.memoria")
        self.server_module.STORE.set_setting("cap.memoria", "off")
        status, body = self.adapter_call(
            "GET", "/api/assistant-adapter/v1/memory/search?q=prova"
        )
        self.assertEqual(status, 403)
        self.assertEqual(body["capability"], "memoria")

    def test_search_filters_by_the_assistant_actor_acl(self):
        # Scritto con il token del pannello (proprietario): visibile a un
        # utente qualunque a livello project, MAI a livello system.
        self.call(
            "POST",
            "/api/memory/project/sito",
            {"text": "il progetto usa Postgres in produzione"},
        )
        self.call(
            "POST",
            "/api/memory/system/core",
            {"text": "regola globale riservata al proprietario"},
        )
        status, body = self.adapter_call(
            "GET", "/api/assistant-adapter/v1/memory/search?q=Postgres+regola&limit=50"
        )
        self.assertEqual(status, 200)
        levels = {row["level"] for row in body["results"]}
        self.assertIn("project", levels)
        self.assertNotIn("system", levels)

    def test_a_secret_memory_is_never_returned_in_clear(self):
        self.call(
            "POST",
            "/api/memory/project/sito",
            {"text": "la chiave e' segretissima", "sensitivity": "secret"},
        )
        status, body = self.adapter_call(
            "GET", "/api/assistant-adapter/v1/memory/search?q=chiave"
        )
        self.assertEqual(status, 200)
        self.assertTrue(body["results"])
        for row in body["results"]:
            self.assertNotIn("segretissima", row["text"])

    def test_propose_self_initiative_of_a_clean_candidate_is_queued_not_saved(self):
        payload = {
            "candidates": [
                {
                    "level": "project",
                    "scopeId": "sito-self-initiative",
                    "text": "il progetto usa Redis per la cache in produzione",
                    "qualityFactors": {
                        "provenance": 1.0,
                        "verification": 1.0,
                        "relevance": 1.0,
                        "completeness": 1.0,
                        "novelty": 1.0,
                        "authorization": 1.0,
                        "outcome": 1.0,
                    },
                }
            ]
        }
        status, body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/memory/propose",
            payload,
            origin={
                "X-Ryzhuk-Origin-Type": "self_initiative",
                "X-Ryzhuk-Origin-Channel": "test",
                "X-Ryzhuk-Origin-Command-Id": "cmd-self",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(body["result"]["saved"], [])
        self.assertEqual(len(body["result"]["queued"]), 1)
        self.assertEqual(body["result"]["queued"][0]["status"], "needs_review")

    def test_propose_owner_command_of_a_clean_candidate_is_saved(self):
        payload = {
            "candidates": [
                {
                    "level": "project",
                    "scopeId": "sito",
                    "text": "il progetto usa Postgres in produzione",
                    "qualityFactors": {
                        "provenance": 1.0,
                        "verification": 1.0,
                        "relevance": 1.0,
                        "completeness": 1.0,
                        "novelty": 1.0,
                        "authorization": 1.0,
                        "outcome": 1.0,
                    },
                }
            ]
        }
        status, body = self.adapter_call(
            "POST", "/api/assistant-adapter/v1/memory/propose", payload
        )
        self.assertEqual(status, 201)
        self.assertEqual(len(body["result"]["saved"]), 1)
        self.assertEqual(body["result"]["queued"], [])

    def test_propose_with_a_secret_is_queued_as_sensitive(self):
        payload = {
            "candidates": [
                {
                    "level": "project",
                    "scopeId": "sito",
                    "text": "la password è hunter2 per il server",
                }
            ]
        }
        status, body = self.adapter_call(
            "POST", "/api/assistant-adapter/v1/memory/propose", payload
        )
        self.assertEqual(status, 201)
        self.assertEqual(body["result"]["saved"], [])
        self.assertEqual(body["result"]["queued"][0]["status"], "sensitive")

    def test_propose_is_403_when_memoria_scrittura_is_off(self):
        # Database condiviso dalla classe: si ripristina a fine test.
        self.addCleanup(
            self.server_module.STORE.delete_setting, "cap.memoria_scrittura"
        )
        self.server_module.STORE.set_setting("cap.memoria_scrittura", "off")
        payload = {
            "candidates": [{"level": "project", "scopeId": "sito", "text": "prova"}]
        }
        status, body = self.adapter_call(
            "POST", "/api/assistant-adapter/v1/memory/propose", payload
        )
        self.assertEqual(status, 403)
        self.assertEqual(body["capability"], "memoria_scrittura")

    def test_propose_untrusted_content_is_always_403(self):
        payload = {
            "candidates": [{"level": "project", "scopeId": "sito", "text": "prova"}]
        }
        status, _body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/memory/propose",
            payload,
            origin={
                "X-Ryzhuk-Origin-Type": "untrusted_content",
                "X-Ryzhuk-Origin-Channel": "test",
                "X-Ryzhuk-Origin-Command-Id": "cmd-untrusted",
            },
        )
        self.assertEqual(status, 403)

    def test_no_adapter_route_allows_patch_delete_or_decide(self):
        self.call("POST", "/api/memory/project/sito", {"text": "un ricordo qualsiasi"})
        for method, path in (
            ("PATCH", "/api/assistant-adapter/v1/memory/project/sito/whatever"),
            ("DELETE", "/api/assistant-adapter/v1/memory/project/sito/whatever"),
            ("POST", "/api/assistant-adapter/v1/memory/review-queue/whatever/decide"),
        ):
            with self.subTest(path=path):
                status, _body = self.adapter_call(method, path, {"action": "approve"})
                self.assertIn(status, (404, 405))


class TestPermissionsSync(AdapterRouteCase):
    """`PUT`/`GET /api/assistant-adapter/v1/permissions` (RFC-008 §5): la
    matrice dell'Assistant sincronizzata verso l'agente `ryzhuk-assistant` di
    `permissions.py`, vista dall'HTTP reale."""

    def test_get_reflects_what_put_applied(self):
        # Il tetto di "memoria" potrebbe essere gia' stato ristretto da un
        # test precedente in questa classe (stesso database, RFC-008 §5: mai
        # piu' permissivo si applica anche fra sincronizzazioni successive) -
        # lo si rialza prima, cosi' questo test verifica solo GET/PUT, non la
        # regola del minimo (gia' coperta da TestSyncAssistantPermissions).
        self.server_module.permissions.set_assistant_levels(
            self.server_module.STORE, {"memoria": "on"}
        )
        status, body = self.adapter_call(
            "PUT",
            "/api/assistant-adapter/v1/permissions",
            {"permissions": {"memory_read": "on"}},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["applied"]["memoria"], "on")
        status, body = self.adapter_call("GET", "/api/assistant-adapter/v1/permissions")
        self.assertEqual(status, 200)
        self.assertEqual(body["permissions"]["memoria"], "on")

    def test_get_needs_no_origin_headers(self):
        status, _body = self.adapter_call(
            "GET", "/api/assistant-adapter/v1/permissions", origin=None
        )
        self.assertEqual(status, 200)

    def test_put_needs_the_peer_token(self):
        status, _body = self.adapter_call(
            "PUT",
            "/api/assistant-adapter/v1/permissions",
            {"permissions": {"memory_read": "on"}},
            bearer=None,
        )
        self.assertEqual(status, 401)

    def test_put_without_origin_is_400(self):
        status, _body = self.adapter_call(
            "PUT",
            "/api/assistant-adapter/v1/permissions",
            {"permissions": {"memory_read": "on"}},
            origin=None,
        )
        self.assertEqual(status, 400)

    def test_never_more_permissive_than_the_agent_already_has(self):
        status, body = self.adapter_call(
            "PUT",
            "/api/assistant-adapter/v1/permissions",
            {"permissions": {"execute_commands": "on"}},
        )
        self.assertEqual(status, 200)
        # "comandi" e' OFF di default: la matrice non lo sblocca da sola.
        self.assertEqual(body["applied"]["comandi"], "off")

    def test_unknown_permission_is_rejected_with_400_and_nothing_applied(self):
        _status, before = self.adapter_call(
            "GET", "/api/assistant-adapter/v1/permissions"
        )
        status, body = self.adapter_call(
            "PUT",
            "/api/assistant-adapter/v1/permissions",
            {"permissions": {"memory_read": "on", "vola_a_caso": "on"}},
        )
        self.assertEqual(status, 400)
        self.assertIn("vola_a_caso", body["unknown"])
        _status, after = self.adapter_call(
            "GET", "/api/assistant-adapter/v1/permissions"
        )
        self.assertEqual(after["permissions"], before["permissions"])

    def test_governor_manage_is_never_granted(self):
        status, body = self.adapter_call(
            "PUT",
            "/api/assistant-adapter/v1/permissions",
            {"permissions": {"governor_manage": "on"}},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["blocked"], ["governor_manage"])
        self.assertNotIn("governor", body["applied"])
        self.assertNotIn("governor_manage", body["applied"])

    def test_every_sync_writes_a_ledger_entry_with_the_diff(self):
        before = len(self.server_module.STORE.ledger.read(limit=1000))
        # "memoria" e' ON di default: chiedere "off" e' un cambiamento vero,
        # cosi' il diff nel dettaglio del registro non e' vuoto.
        status, body = self.adapter_call(
            "PUT",
            "/api/assistant-adapter/v1/permissions",
            {"permissions": {"memory_read": "off"}},
        )
        self.assertEqual(status, 200)
        after = self.server_module.STORE.ledger.read(limit=1000)
        self.assertEqual(len(after), before + 1)
        last = after[0]
        self.assertEqual(last["actorId"], "ryzhuk-assistant")
        self.assertIn("memoria", last["detail"])

    def test_a_no_op_sync_still_writes_a_ledger_entry(self):
        before = len(self.server_module.STORE.ledger.read(limit=1000))
        status, _body = self.adapter_call(
            "PUT",
            "/api/assistant-adapter/v1/permissions",
            {"permissions": {"execute_commands": "off"}},
        )
        self.assertEqual(status, 200)
        after = self.server_module.STORE.ledger.read(limit=1000)
        self.assertEqual(len(after), before + 1)
        self.assertIn("nessuna modifica", after[0]["detail"])


class TestLocalModelProfiles(AdapterRouteCase):
    """`/api/assistant-adapter/v1/local-models/profiles*` (T-041b, RFC-011
    §3.2 «una sola fonte, due pannelli»): l'Assistant legge e modifica i
    profili di Ryzhuk OS SOLO tramite queste rotte. Scrive per davvero
    nell'archivio reale (`local_model_profile.DEFAULT_ARCHIVE_DIR`, la stessa
    fonte del pannello di Ryzhuk OS - nessun secondo archivio di prova): ogni
    test ripulisce il profilo di prova che ha creato."""

    PROFILE_ID = "test-adapter-t041b"
    BASE_PATH = "/api/assistant-adapter/v1/local-models/profiles/" + PROFILE_ID

    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(self._delete_test_profile)
        self._delete_test_profile()  # nessun residuo di un run precedente interrotto
        # "instradare" e' OFF di default (B3): senza accenderlo ogni PUT/rollback
        # negherebbe con 403 prima di arrivare al codice sotto test.
        self.addCleanup(self.server_module.STORE.delete_setting, "cap.instradare")
        self.server_module.STORE.set_setting("cap.instradare", "on")
        self.server_module.permissions.set_assistant_levels(
            self.server_module.STORE, {"instradare": "on"}
        )

    def _archive_dir(self):
        return self.server_module.local_model_profile.DEFAULT_ARCHIVE_DIR

    def _delete_test_profile(self) -> None:
        import shutil

        archive = self._archive_dir()
        profile_file = archive / (self.PROFILE_ID + ".json")
        if profile_file.exists():
            profile_file.unlink()
        history_root = archive / self.PROFILE_ID
        if history_root.exists():
            shutil.rmtree(history_root)

    def _profile_body(self, **overrides) -> dict:
        data = {
            "ollama_tag": "qwen-test:0.1",
            "roles": {"assigned": ["general"]},
            "generation": {"temperature": 0.2, "num_ctx": 8192},
        }
        data.update(overrides)
        return data

    def test_get_unknown_profile_is_404(self):
        status, body = self.adapter_call("GET", self.BASE_PATH, origin=None)
        self.assertEqual(status, 404)

    def test_list_includes_the_profile_after_it_is_created(self):
        status, body = self.adapter_call(
            "PUT", self.BASE_PATH, {**self._profile_body(), "expectedRevision": 0}
        )
        self.assertEqual(status, 200)
        status, body = self.adapter_call(
            "GET", "/api/assistant-adapter/v1/local-models/profiles", origin=None
        )
        self.assertEqual(status, 200)
        self.assertIn(self.PROFILE_ID, {p["id"] for p in body["profiles"]})

    def test_diff_previews_without_writing_anything(self):
        status, body = self.adapter_call(
            "POST", self.BASE_PATH + "/diff", self._profile_body(), origin=None
        )
        self.assertEqual(status, 200)
        self.assertIsNone(body["currentRevision"])
        self.assertTrue(
            any(change["path"] == "ollama_tag" for change in body["changes"])
        )
        status, _body = self.adapter_call("GET", self.BASE_PATH, origin=None)
        self.assertEqual(status, 404)  # il diff non ha creato il profilo

    def test_diff_of_an_invalid_candidate_is_400(self):
        status, body = self.adapter_call(
            "POST",
            self.BASE_PATH + "/diff",
            {"roles": {"assigned": ["ruolo-inventato"]}},
            origin=None,
        )
        self.assertEqual(status, 400)

    def test_put_creates_then_updates_with_the_right_expected_revision(self):
        status, body = self.adapter_call(
            "PUT", self.BASE_PATH, {**self._profile_body(), "expectedRevision": 0}
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["profile"]["revision"], 1)
        status, body = self.adapter_call(
            "PUT",
            self.BASE_PATH,
            {
                **self._profile_body(generation={"temperature": 0.9, "num_ctx": 8192}),
                "expectedRevision": 1,
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["profile"]["revision"], 2)
        self.assertEqual(body["profile"]["generation"]["temperature"], 0.9)

    def test_put_with_a_stale_expected_revision_is_409(self):
        status, _body = self.adapter_call(
            "PUT", self.BASE_PATH, {**self._profile_body(), "expectedRevision": 0}
        )
        self.assertEqual(status, 200)
        status, body = self.adapter_call(
            "PUT", self.BASE_PATH, {**self._profile_body(), "expectedRevision": 0}
        )
        self.assertEqual(status, 409)
        self.assertEqual(body["currentRevision"], 1)

    def test_put_without_expected_revision_is_400(self):
        status, body = self.adapter_call("PUT", self.BASE_PATH, self._profile_body())
        self.assertEqual(status, 400)

    def test_put_is_403_when_instradare_is_off(self):
        self.server_module.STORE.set_setting("cap.instradare", "off")
        status, body = self.adapter_call(
            "PUT", self.BASE_PATH, {**self._profile_body(), "expectedRevision": 0}
        )
        self.assertEqual(status, 403)
        self.assertEqual(body["capability"], "instradare")

    def test_put_records_the_assistant_as_author_in_the_signed_ledger(self):
        status, _body = self.adapter_call(
            "PUT", self.BASE_PATH, {**self._profile_body(), "expectedRevision": 0}
        )
        self.assertEqual(status, 200)
        rows = self.server_module.STORE.ledger.read(limit=1000)
        saved = next(
            row for row in rows if row["action"] == "local_model_profile.saved"
        )
        self.assertEqual(saved["actor"], "agente")
        self.assertEqual(saved["actorId"], "ryzhuk-assistant")

    def test_rollback_restores_the_previous_revision_and_is_audited(self):
        status, _body = self.adapter_call(
            "PUT", self.BASE_PATH, {**self._profile_body(), "expectedRevision": 0}
        )
        self.assertEqual(status, 200)
        status, _body = self.adapter_call(
            "PUT",
            self.BASE_PATH,
            {
                **self._profile_body(generation={"temperature": 0.9, "num_ctx": 8192}),
                "expectedRevision": 1,
            },
        )
        self.assertEqual(status, 200)
        status, body = self.adapter_call("POST", self.BASE_PATH + "/rollback", {})
        self.assertEqual(status, 200)
        self.assertEqual(body["profile"]["generation"]["temperature"], 0.2)
        rows = self.server_module.STORE.ledger.read(limit=1000)
        rolled = next(
            row for row in rows if row["action"] == "local_model_profile.rollback"
        )
        self.assertEqual(rolled["actorId"], "ryzhuk-assistant")

    def test_rollback_of_an_unknown_profile_is_404(self):
        status, body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/local-models/profiles/non-esiste/rollback",
            {},
        )
        self.assertEqual(status, 404)

    def test_rollback_without_an_earlier_revision_is_400(self):
        status, _body = self.adapter_call(
            "PUT", self.BASE_PATH, {**self._profile_body(), "expectedRevision": 0}
        )
        self.assertEqual(status, 200)
        status, body = self.adapter_call("POST", self.BASE_PATH + "/rollback", {})
        self.assertEqual(status, 400)

    def test_rollback_is_403_when_instradare_is_off(self):
        status, _body = self.adapter_call(
            "PUT", self.BASE_PATH, {**self._profile_body(), "expectedRevision": 0}
        )
        self.assertEqual(status, 200)
        self.server_module.STORE.set_setting("cap.instradare", "off")
        status, body = self.adapter_call("POST", self.BASE_PATH + "/rollback", {})
        self.assertEqual(status, 403)


class TestEmergency(AdapterRouteCase):
    """Revisione Director (decisione 1): il 423 deve riflettere l'emergenza
    REALE - qui si tirano DAVVERO i kill switch di Ryzhuk OS con le rotte
    reali (`ServerCase.call`, token del pannello), non un controller privato
    dell'adattatore che nessun'altra parte del sistema puo' mai attivare."""

    WRITE_ROUTES = (
        (
            "POST",
            "/api/assistant-adapter/v1/tasks",
            {"office": "web", "title": "Bloccato"},
        ),
        (
            "POST",
            "/api/assistant-adapter/v1/proposals",
            {"path": "README.md", "search": "x", "replace": "y"},
        ),
        ("POST", "/api/assistant-adapter/v1/audit", TestAudit.ENVELOPE),
        (
            "POST",
            "/api/assistant-adapter/v1/models/route",
            {"alias": "economy-fast", "role": "Triage"},
        ),
        (
            "POST",
            "/api/assistant-adapter/v1/context/build",
            {"query": "prova emergenza"},
        ),
        (
            "POST",
            "/api/assistant-adapter/v1/memory/propose",
            {
                "candidates": [
                    {"level": "project", "scopeId": "sito", "text": "prova emergenza"}
                ]
            },
        ),
        (
            "PUT",
            "/api/assistant-adapter/v1/permissions",
            {"permissions": {"execute_commands": "on"}},
        ),
        (
            "PUT",
            "/api/assistant-adapter/v1/local-models/profiles/test-adapter-t041b-emergency",
            {
                "ollama_tag": "qwen-test:0.1",
                "roles": {"assigned": ["general"]},
                "generation": {"temperature": 0.2, "num_ctx": 8192},
                "expectedRevision": 0,
            },
        ),
        (
            "POST",
            "/api/assistant-adapter/v1/local-models/profiles/test-adapter-t041b-emergency/rollback",
            {},
        ),
    )

    def test_the_real_security_kill_switch_blocks_every_write_with_423_then_releases(
        self,
    ):
        status, _ = self.call(
            "POST", "/api/security/killswitch", {"action": "pull", "scope": "global"}
        )
        self.assertEqual(status, 200)
        try:
            for method, path, payload in self.WRITE_ROUTES:
                with self.subTest(path=path):
                    status, _ = self.adapter_call(method, path, payload)
                    self.assertEqual(status, 423)
        finally:
            status, _ = self.call(
                "POST",
                "/api/security/killswitch",
                {"action": "release", "scope": "global"},
            )
            self.assertEqual(status, 200)
        # Freno tolto per davvero: la scrittura torna a passare (200/201/202).
        status, body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/tasks",
            {"office": "web", "title": "Sbloccato dopo il rilascio"},
        )
        self.assertEqual(status, 201)

    def test_the_real_compute_kill_switch_blocks_every_write_with_423_then_releases(
        self,
    ):
        status, _ = self.call(
            "POST",
            "/api/compute/kill-switch",
            {"confirm": True, "reason": "prova T-017"},
        )
        self.assertEqual(status, 200)
        try:
            for method, path, payload in self.WRITE_ROUTES:
                with self.subTest(path=path):
                    status, _ = self.adapter_call(method, path, payload)
                    self.assertEqual(status, 423)
        finally:
            status, _ = self.call(
                "POST", "/api/compute/kill-switch/release", {"confirm": True}
            )
            self.assertEqual(status, 200)
        status, body = self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/tasks",
            {"office": "web", "title": "Sbloccato dopo il rilascio del calcolo"},
        )
        self.assertEqual(status, 201)

    def test_emergency_does_not_block_reads(self):
        status, _ = self.call(
            "POST", "/api/security/killswitch", {"action": "pull", "scope": "global"}
        )
        self.assertEqual(status, 200)
        try:
            status, _body = self.adapter_call(
                "GET", "/api/assistant-adapter/v1/state", origin=None
            )
            self.assertEqual(status, 200)
        finally:
            status, _ = self.call(
                "POST",
                "/api/security/killswitch",
                {"action": "release", "scope": "global"},
            )
            self.assertEqual(status, 200)


if __name__ == "__main__":
    import unittest

    unittest.main()
