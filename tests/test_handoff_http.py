"""Authenticated HTTP path used by the handoff panel; no provider calls."""

from concurrent.futures import ThreadPoolExecutor
import json
import re
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from ryzhuk_os import server
from ryzhuk_os.contracts.work_order import DataClassification, Office, RiskLevel, WorkOrder
from ryzhuk_os.contracts.workflow import WorkflowCheckpoint, WorkflowTransition
from ryzhuk_os.governed_runtime import GovernedAgentRuntime
from ryzhuk_os.model_gateway import CatalogEntry, Gateway
from ryzhuk_os.store import Store

BASE = "/api/operating/handoffs"


class HandoffHttpTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "handoffs.sqlite"
        self.store = Store(self.path)
        if hasattr(self.store, "close"):
            self.addCleanup(self.store.close)
        self.runtime = GovernedAgentRuntime(
            self.store.contracts, gateway=Gateway(environ={}), cost_store=self.store,
            workflow_store=self.store.workflow_store, authorize=lambda _request: True,
        )
        self.admin = self.store.add_user(server.ADMIN_USERNAME, "unused", "admin")
        self.operator = self.store.add_user("operatore-test", "unused", "operator")
        self.writer = self.store.add_agent(name="Scrittore", owner=self.admin["id"])
        self.review = self.store.add_agent(name="Revisore", owner=self.admin["id"])
        self.outside = self.store.add_agent(name="Altro utente", owner=self.operator["id"])
        scenario = patch.multiple(
            server, STORE=self.store, GOVERNED_RUNTIME=self.runtime,
            TOKEN="test-owner-token", SESSIONS={"test-operator-token": self.operator["id"]},
        )
        self.addCleanup(scenario.stop)
        scenario.start()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        t = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": .03})
        t.start()
        self.addCleanup(t.join, 2)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def request(self, method, path, body=None, *, token="test-owner-token"):
        connection = HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=5)
        try:
            headers = {"Content-Type": "application/json"}
            if token:
                headers["X-Hub-Token"] = token
            connection.request(method, path, None if body is None else json.dumps(body), headers)
            response = connection.getresponse()
            raw = response.read()
            return response.status, json.loads(raw)
        finally:
            connection.close()

    def create(self, **fields):
        status, result = self.request("POST", BASE + "/order", {
            "titolo": "Guida", "obiettivo": "Preparare una guida",
            "agente": self.writer["id"],
            **fields,
        })
        self.assertEqual(status, 201, result)
        return result["order"]

    def propose(self, order, agent):
        return self.request("POST", BASE, {
            "incarico": order["id"], "destinatario": agent["id"],
            "riepilogo": "Prima versione", "riferimento": "guida.md",
            "prossimo passo": "Controlla l’esempio",
        })

    def test_order_memory_references_are_scoped_and_follow_persisted_revisions(self):
        order = self.create()
        scope = order["projectId"]
        path = f"{BASE}/order/{order['id']}/memory-references"
        memory = self.store.shared_memory
        keep = memory.remember("project", scope, "Testo riservato verbale", self.admin,
                               title="Verbale", source_kind="documento", source_ref="guida.md")
        memory.remember("project", "progetto-esterno", "Verbale esterno", self.admin)
        memory.remember("mission", scope, "Verbale missione", self.admin)
        memory.remember("personal", self.admin["id"], "Verbale personale", self.admin)
        memory.remember("project", scope, "Verbale archiviato", self.admin, status="archived")
        outside = self.runtime.work_orders.create(
            project_id="progetto-esterno", assigned_agent=self.writer["id"],
            title="Esterno", objective="Fuori dal progetto locale",
        )
        other_agent = self.runtime.work_orders.create(
            project_id=scope, assigned_agent=self.outside["id"],
            title="Altro agente", objective="Agente di un altro account",
        )
        for forbidden in (outside, other_agent):
            self.assertEqual(self.request(
                "GET", f"{BASE}/order/{forbidden.id}/memory-references",
            )[0], 404)
        self.assertEqual(self.request("GET", path, token="test-operator-token")[0], 403)
        self.assertEqual(self.request("GET", path + "?q=" + "a" * 161)[0], 400)
        self.assertEqual(self.request("GET", path + "?q=sconosciuto")[1]["references"], [])

        with patch.object(server.GOVERNED_RUNTIME, "prepare") as prepare:
            status, data = self.request("GET", path + "?q=verbale&scopeId=progetto-esterno")
        prepare.assert_not_called()
        self.assertEqual(status, 200, data)
        self.assertEqual(data["scopeId"], scope)
        self.assertEqual(len(data["references"]), 1)
        ref = data["references"][0]
        self.assertEqual(ref["reference"], f"memoria:{keep['id']}@{keep['revision']}")
        self.assertEqual((ref["sourceKind"], ref["sourceRef"], ref["actor"]),
                         ("documento", "guida.md", self.admin["id"]))
        self.assertNotIn("text", ref)
        self.assertNotIn("Testo riservato", json.dumps(data))

        status, proposal = self.request("POST", BASE, {
            "incarico": order["id"], "destinatario": self.review["id"],
            "riepilogo": "Verbale disponibile", "riferimento": ref["reference"],
            "prossimo passo": "Verifica il riferimento",
        })
        self.assertEqual(status, 201, proposal)
        status, view = self.request("GET", BASE)
        self.assertEqual(status, 200, view)
        handoff = next(row for row in view["proposals"] if row["message_id"] == proposal["proposalId"])
        self.assertEqual(handoff["artifact_refs"], [ref["reference"]])
        self.assertNotIn("Testo riservato", json.dumps(handoff))

        newer = memory.patch("project", scope, keep["id"], self.admin,
                             keep["revision"], {"title": "Verbale corretto"})
        reopened = Store(self.path)
        self.addCleanup(reopened.close)
        with patch.object(server, "STORE", reopened):
            status, data = self.request("GET", path + "?q=corretto")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["references"][0]["reference"],
                         f"memoria:{keep['id']}@{newer['revision']}")

    def test_chat_submission_is_not_delivered_again_during_or_after_first_call(self):
        path = f"/api/agents/{self.writer['id']}/say"
        key = "a" * 32
        payload = {"text": "Prova di chat", "submissionId": key}
        entered = threading.Event()
        release = threading.Event()
        delivered = []

        def say(agent_id, text, _attach):
            delivered.append((agent_id, text))
            entered.set()
            if not release.wait(5):
                raise AssertionError("test response not released")
            return {"jobId": "test-job"}

        with patch.object(server.HUB, "say_to_agent", side_effect=say):
            with ThreadPoolExecutor(max_workers=1) as pool:
                original = pool.submit(self.request, "POST", path, payload)
                try:
                    self.assertTrue(entered.wait(4))
                    self.assertEqual(self.request("POST", path, payload), (202, {"submission": "pending"}))
                    self.assertEqual(self.request("POST", path, {**payload, "text": "different"})[0], 409)
                    self.assertEqual(self.request("POST", path, payload, token="test-operator-token")[0], 404)
                finally:
                    release.set()
                code, result = original.result(5)
                self.assertEqual((code, result["submission"]), (200, "accepted"))
            code, result = self.request("POST", path, payload)
            self.assertEqual((code, result), (200, {"submission": "accepted", "duplicate": True}))
        self.assertEqual(delivered, [(self.writer["id"], "Prova di chat")])

    def test_room_turn_and_director_are_linked_to_same_submission(self):
        room = self.store.add_room("Prova", "", "manual", self.admin["id"])
        room_path = f"/api/rooms/{room['id']}/say"
        body = {"text": "Prova", "submissionId": "b" * 32, "thenTurn": True, "rounds": 2}
        with patch.object(server.ORGANIZATION, "room_lead", return_value=None),              patch.object(server.HUB, "room_say", return_value={"ok": True}) as say,              patch.object(server.HUB, "room_turn") as turn,              patch.object(server.ORGANIZATION, "director_chat", return_value={"ok": True}) as director:
            self.assertEqual(self.request("POST", room_path, body)[0], 200)
            self.assertEqual(self.request("POST", room_path, body)[0], 200)
            self.assertEqual(self.request("POST", "/api/director/say", body)[0], 409)
            new = {**body, "submissionId": "c" * 32}
            self.assertEqual(self.request("POST", "/api/director/say", new)[0], 200)
            self.assertEqual(self.request("POST", "/api/director/say", new)[0], 200)
            say.assert_called_once()
            turn.assert_called_once()
            director.assert_called_once()

    def test_uncertain_submission_after_reopen_is_not_replayed(self):
        path = f"/api/agents/{self.writer['id']}/say"
        payload = {"text": "Esito sconosciuto", "submissionId": "d" * 32}
        with patch.object(self.store, "finish_chat_submission", side_effect=RuntimeError("test interruption")),              patch.object(server.HUB, "say_to_agent", return_value={"ok": True}) as say:
            self.assertEqual(self.request("POST", path, payload)[0], 500)
            say.assert_called_once()
        reopened = Store(self.path)
        self.addCleanup(reopened.close)
        with patch.object(server, "STORE", reopened), patch.object(server.HUB, "say_to_agent") as say:
            self.assertEqual(self.request("POST", path, payload), (202, {"submission": "pending"}))
            say.assert_not_called()

    def test_first_assignment_rolls_back_order_when_inbox_write_fails(self):
        reopened = Store(self.path)
        self.addCleanup(reopened.close)
        other = GovernedAgentRuntime(reopened.contracts)
        seen = []

        def notice_arrived(message):
            saved = other.work_orders.get(message.task_id)
            seen.append((saved.id, saved.state, saved.assigned_agent))

        self.addCleanup(self.runtime.bus.subscribe(notice_arrived))
        with patch.object(self.store.contracts, "append_event", side_effect=RuntimeError("test rollback")):
            code, _ = self.request("POST", BASE + "/order", {
                "titolo": "Guida", "obiettivo": "Controllo ordine e posta",
                "agente": self.writer["id"],
            })
        self.assertEqual(code, 500)
        self.assertEqual(other.work_orders.list(), [])
        self.assertEqual(other.bus.pending(self.writer["id"]), [])
        self.assertEqual(reopened.contracts.events(), [])
        self.assertEqual(seen, [])

        saved = self.create()
        self.assertEqual(seen, [(saved["id"], "assigned", self.writer["id"])])
        self.assertEqual(len(other.bus.pending(self.writer["id"], task_id=saved["id"])), 1)

    def test_reassignment_rolls_back_revision_when_inbox_write_fails(self):
        saved = self.create()
        with patch.object(self.store.contracts, "append_event", side_effect=RuntimeError("test rollback")):
            with self.assertRaisesRegex(RuntimeError, "test rollback"):
                self.runtime.work_orders.assign(saved["id"], self.review["id"])
        current = self.runtime.work_orders.get(saved["id"])
        self.assertEqual((current.revision, current.assigned_agent),
                         (saved["revision"], self.writer["id"]))
        self.assertEqual(self.runtime.bus.pending(self.review["id"]), [])

    def test_same_creation_submission_replays_after_restart_without_second_assignment(self):
        path = BASE + "/order"
        payload = {
            "titolo": "Guida", "obiettivo": "Controllo invio",
            "agente": self.writer["id"], "submissionId": "4" * 32,
        }

        def request_order():
            return self.request("POST", path, payload)

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = [p.result(5) for p in (pool.submit(request_order), pool.submit(request_order))]
        self.assertEqual([code for code, _ in result], [201, 201])
        first = result[0][1]["order"]
        self.assertEqual(result[1][1]["order"], first)
        other_store = Store(self.path)
        self.addCleanup(other_store.close)
        other_runtime = GovernedAgentRuntime(other_store.contracts)
        with patch.multiple(server, STORE=other_store, GOVERNED_RUNTIME=other_runtime):
            self.assertEqual(request_order(), result[0])
            self.assertEqual(self.request("POST", path, {**payload, "titolo": "Altro"})[0], 409)
            self.assertEqual(self.request("POST", path, payload, token="test-operator-token")[0], 403)
            another = self.request("POST", path, {**payload, "submissionId": "5" * 32})
        self.assertEqual(another[0], 201)
        self.assertNotEqual(another[1]["order"]["id"], first["id"])
        self.assertEqual(len(other_runtime.work_orders.list()), 2)
        self.assertEqual(len(other_runtime.bus.pending(self.writer["id"], task_id=first["id"])), 1)

    def test_creation_receipt_failure_leaves_the_same_submission_retryable(self):
        path = BASE + "/order"
        payload = {
            "titolo": "Guida", "obiettivo": "Controllo rollback della ricevuta",
            "agente": self.writer["id"], "submissionId": "6" * 32,
        }
        original = self.store.contracts.append_event

        def fail_receipt(event):
            if event.event_type.endswith(".creation-receipt.v1"):
                raise RuntimeError("test receipt write interrupted")
            original(event)

        with patch.object(self.store.contracts, "append_event", side_effect=fail_receipt):
            self.assertEqual(self.request("POST", path, payload)[0], 500)
        self.assertEqual(self.runtime.work_orders.list(), [])
        self.assertEqual(self.runtime.bus.pending(self.writer["id"]), [])
        self.assertEqual(self.request("POST", path, payload)[0], 201)
        self.assertEqual(len(self.runtime.bus.pending(self.writer["id"])), 1)

    def test_new_proposal_cannot_replace_the_revision_seen_in_the_panel(self):
        order = self.create()
        other = self.store.add_agent(name="Altro autore", owner=self.admin["id"])
        self.runtime.work_orders.assign(order["id"], other["id"])
        latest = self.runtime.work_orders.get(order["id"])
        self.assertNotEqual(latest.revision, order["revision"])
        payload = {
            "incarico": order["id"], "destinatario": self.review["id"],
            "riepilogo": "Prima versione", "riferimento": "guida.md",
            "prossimo passo": "Controlla l’esempio", "submissionId": "8" * 32,
            "expectedRevision": order["revision"],
        }
        for invalid in (None, True, 0, "1"):
            self.assertEqual(self.request("POST", BASE, {**payload, "expectedRevision": invalid})[0], 400)
        status, response = self.request("POST", BASE, payload)
        self.assertEqual(status, 409, response)
        self.assertIn("Riapri il pannello", response["error"])
        self.assertEqual(self.runtime.bus.handoffs_for(order["id"]), [])
        status, response = self.request("POST", BASE, {**payload, "expectedRevision": latest.revision})
        self.assertEqual(status, 201, response)
        message = self.runtime.bus.message(response["proposalId"])
        self.assertEqual(message.work_order_revision, latest.revision)

    def test_retrying_a_proposal_after_acceptance_never_reopens_it(self):
        order = self.create()
        payload = {
            "incarico": order["id"], "destinatario": self.review["id"],
            "riepilogo": "Prima versione", "riferimento": "guida.md",
            "prossimo passo": "Controlla l’esempio", "submissionId": "7" * 32,
            "expectedRevision": order["revision"],
        }
        seen = []
        self.addCleanup(self.runtime.bus.subscribe(seen.append))
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(self.request, "POST", BASE, payload) for _ in range(2)]
            first, second = [call.result(5) for call in calls]
        self.assertEqual(first[0], 201, first)
        self.assertEqual(second, first)
        proposal_id = first[1]["proposalId"]
        self.assertEqual([msg.message_id for msg in seen], [proposal_id])
        accept_url = f"{BASE}/{proposal_id}/decide"
        self.assertEqual(self.request("POST", accept_url, {"azione": "accetta"})[0], 200)

        other_store = Store(self.path)
        self.addCleanup(other_store.close)
        other_runtime = GovernedAgentRuntime(other_store.contracts)
        with patch.multiple(server, STORE=other_store, GOVERNED_RUNTIME=other_runtime):
            self.assertEqual(self.request("POST", BASE, payload), first)
            current = other_runtime.work_orders.get(order["id"])
            self.assertEqual(self.request(
                "POST", BASE, {**payload, "expectedRevision": current.revision},
            )[0], 409)
            self.assertEqual(self.request("POST", BASE, {**payload, "riferimento": "altro.md"})[0], 409)
            self.assertEqual(self.request("POST", BASE, payload, token="test-operator-token")[0], 403)
        self.assertEqual(other_runtime.bus.status(proposal_id), "accepted")
        self.assertEqual(len(other_runtime.bus.handoffs_for(order["id"])), 1)
        self.assertEqual(other_runtime.work_orders.get(order["id"]).assigned_agent,
                         self.review["id"])

    def test_create_decline_then_accept_and_verify_owner_audit(self):
        order = self.create()
        status, rejected = self.propose(order, self.review)
        self.assertEqual(status, 201, rejected)
        status, response = self.request("POST", BASE + "/" + rejected["proposalId"] + "/decide", {
            "azione": "rifiuta", "motivo": "Manca un esempio",
        })
        self.assertEqual((status, response.get("status")), (200, "rejected"), response)
        self.assertEqual(self.runtime.work_orders.get(order["id"]).assigned_agent, self.writer["id"])
        status, proposed = self.propose(order, self.review)
        self.assertEqual(status, 201, proposed)
        path = BASE + "/" + proposed["proposalId"] + "/decide"
        for _ in range(2):
            status, response = self.request("POST", path, {"azione": "accetta"})
            self.assertEqual(status, 200, response)
            self.assertEqual(response["order"]["state"], "assigned")
            self.assertEqual(response["order"]["assignedAgent"], self.review["id"])
        status, dashboard = self.request("GET", BASE)
        self.assertEqual(status, 200, dashboard)
        self.assertEqual({p["status"] for p in dashboard["proposals"]}, {"accepted", "rejected"})
        self.assertEqual(len(self.runtime.bus.pending(self.review["id"], message_types=("task_assignment",))), 1)
        events = self.store.contracts.events(proposed["proposalId"])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].actor_type, "owner")
        self.assertEqual(events[0].actor_id, self.admin["id"])

    def test_model_preview_cannot_publicize_or_execute_a_private_order(self):
        order = self.create()
        self.assertEqual(order["dataClassification"], "confidential")
        path = "/api/operating/work-orders/" + order["id"] + "/prepare"
        payload = {
            "modelAlias": "economy-fast", "previewOnly": True,
            "dataClassification": "public", "offlineProviders": ["Ollama"],
        }
        code, blocked = self.request("POST", path, payload)
        self.assertEqual(code, 200, blocked)
        self.assertFalse(blocked["routeAllowed"])
        self.assertIn("no remote fallback", blocked["routeReason"])
        self.assertEqual(blocked["context"], {})
        self.assertEqual(self.request("POST", "/api/operating/execute", {
            "workOrderId": order["id"], "target": "local",
        })[0], 409)
        self.assertEqual(self.request("POST", path, payload, token="test-operator-token")[0], 403)

        with patch.object(self.runtime.model_router, "gateway", Gateway(
            roster=(CatalogEntry("Ollama", "Demo", "fake-only", ("economy-fast",), 20000,
                                 "free", free=True),),
            environ={}, offline_providers=("Ollama",),
        )):
            with patch.object(self.runtime, "_context_for_order", side_effect=AssertionError):
                code, allowed = self.request("POST", path, payload)
        self.assertEqual(code, 200, allowed)
        self.assertTrue(allowed["routeAllowed"])
        self.assertEqual(allowed["modelId"], "fake-only")
        self.assertEqual(allowed["context"], {})
        self.assertEqual(self.runtime.work_orders.get(order["id"]).state, "assigned")

    def test_preview_uses_inventory_only_for_a_non_confidential_order(self):
        internal_order = self.create(riservatezza="internal")
        private_order = self.create()
        entries = (
            CatalogEntry("Ollama", "Demo", "ollama/fake", ("economy-fast",), 20000,
                         "free", free=True),
        )
        with patch.object(
            server.local_team, "preview_catalog",
            return_value=server.local_team.LocalPreviewCatalog("listed", entries),
        ) as probe:
            args = {"modelAlias": "economy-fast", "previewOnly": True}
            code, internal = self.request("POST",
                f"/api/operating/work-orders/{internal_order['id']}/prepare", args)
            self.assertEqual(code, 200, internal)
            self.assertTrue(internal["routeAllowed"])
            self.assertTrue(internal["localInventory"])
            self.assertEqual(internal["localInventoryStatus"], "listed")
            self.assertEqual(internal["context"], {})
            code, private = self.request("POST",
                f"/api/operating/work-orders/{private_order['id']}/prepare", args)
            self.assertEqual(code, 200, private)
            self.assertFalse(private["routeAllowed"])
            self.assertFalse(private["localInventory"])
            self.assertEqual(private["localInventoryStatus"], "not_checked")
            probe.assert_called_once_with()

    def test_model_estimate_never_creates_cost_alerts_or_calls_a_provider(self):
        order = self.create(riservatezza="internal", budgetUsd=1)
        path = f"/api/operating/work-orders/{order['id']}/prepare"
        payload = {"modelAlias": "economy-fast", "previewOnly": True}
        self.store.set_setting("modalita_costi", "budget_protetto")
        self.store.set_setting("soglia_conferma_costo", 0.0001)
        gateway = Gateway(
            roster=(CatalogEntry("Anthropic", "Demo", "claude-sonnet-5", ("economy-fast",),
                                 20000, "standard"),),
            environ={"ANTHROPIC_API_KEY": "fixture-only"},
        )
        with (
            patch.object(server.local_team, "preview_catalog",
                         return_value=server.local_team.LocalPreviewCatalog("unavailable")),
            patch.object(self.runtime.model_router, "gateway", gateway),
            patch.object(self.runtime, "_context_for_order", side_effect=AssertionError),
        ):
            before = self.runtime.observability.export()
            inbox_before = self.runtime.bus.pending(self.writer["id"])
            for _ in range(2):
                status, result = self.request("POST", path, payload)
                self.assertEqual(status, 200, result)
                self.assertFalse(result["routeAllowed"])
                self.assertEqual(result["routeDecision"], "ask")
                self.assertEqual(result["localInventoryStatus"], "unavailable")
                self.assertGreater(float(result["estimatedCostUsd"]), 0)
                self.assertEqual((result["modelId"], result["context"]), ("", {}))
            self.assertEqual(self.runtime.bus.pending(self.writer["id"]), inbox_before)
            self.assertEqual(self.runtime.observability.export(), before)
            self.store.set_setting("soglia_conferma_costo", 1)
            status, result = self.request("POST", path, payload)
            self.assertEqual(status, 200, result)
            self.assertEqual(result["routeDecision"], "allow")
            self.assertTrue(result["routeAllowed"])
            self.assertEqual(result["modelId"], "claude-sonnet-5")
            self.assertGreater(float(result["estimatedCostUsd"]), 0)
        self.assertEqual(self.runtime.work_orders.get(order["id"]).state, "assigned")
        self.assertEqual(self.store.mission_spent(order["id"]), 0)

    def test_execute_cannot_submit_an_order_assigned_to_another_owner(self):
        order = self.runtime.work_orders.create(
            project_id="altro", assigned_agent=self.outside["id"],
            title="Esterno", objective="Non inoltrare questo incarico",
            data_classification=server.DataClassification.INTERNAL,
        )
        with patch.object(server.OPERATING_SPINE.execution, "submit") as submit:
            code, _ = self.request("POST", "/api/operating/execute", {"workOrderId": order.id})
            self.assertEqual(code, 404)
        submit.assert_not_called()

    def test_invalid_budget_or_classification_is_rejected(self):
        payload = {"titolo": "Guida", "obiettivo": "Prova", "agente": self.writer["id"]}
        for extra in ({"budgetUsd": "NaN"}, {"budgetUsd": -1}, {"budgetUsd": True},
                      {"riservatezza": "open"}):
            self.assertEqual(self.request("POST", BASE + "/order", payload | extra)[0], 400)

    def test_panel_can_only_finalize_a_real_saved_receipt(self):
        order = self.create(riservatezza="internal")
        order_id = order["id"]
        code, proposal = self.propose(order, self.review)
        self.assertEqual(code, 201, proposal)
        code, accepted = self.request("POST", f"{BASE}/{proposal['proposalId']}/decide",
                                      {"azione": "accetta"})
        self.assertEqual(code, 200, accepted)
        self.assertEqual(accepted["order"]["assignedAgent"], self.review["id"])
        path = f"{BASE}/order/{order_id}/finish-saved"
        self.assertEqual(self.request("POST", path, {"position": 1})[0], 409)
        calls = []

        class FakeAdapter:
            def execute(self, request):
                calls.append((request.work_order_id, request.agent_id))
                return {"answer": "fixture-only"}

        with patch.object(self.store.workflow_store, "record_work_execution_result",
                          side_effect=RuntimeError("test interruption")):
            with self.assertRaisesRegex(ValueError, "Risultato ricevuto ma non registrato"):
                self.runtime.execute(order_id, FakeAdapter())
        status = self.store.workflow_store.work_execution_status(order_id)
        position = status["position"]
        self.assertEqual(status["status"], "execution_returned")
        reopened = Store(self.path)
        self.addCleanup(reopened.close)
        reloaded = GovernedAgentRuntime(
            reopened.contracts, cost_store=reopened, workflow_store=reopened.workflow_store,
        )
        with patch.multiple(server, STORE=reopened, GOVERNED_RUNTIME=reloaded):
            code, board = self.request("GET", BASE)
            self.assertEqual(code, 200)
            visible = next(item for item in board["orders"] if item["id"] == order_id)
            self.assertEqual(visible["assignedAgent"], self.review["id"])
            self.assertEqual(visible["lastExecution"]["status"], "execution_returned")
            self.assertEqual(self.request("POST", path, {"position": position-1})[0], 409)
            self.assertEqual(
                self.request("POST", path, {"position": position}, token="test-operator-token")[0],
                403,
            )
            for _ in range(2):
                code, payload = self.request("POST", path, {"position": position})
                self.assertEqual(code, 200, payload)
                self.assertEqual(payload["status"], "execution_succeeded")
                self.assertNotIn("fixture-only", json.dumps(payload))
        saved = reopened.workflow_store.current_work_execution(order_id)
        self.assertEqual(saved.payload["operatorId"], self.admin["id"])
        self.assertEqual(reloaded.work_orders.get(order_id).state, "completed")
        self.assertEqual(calls, [(order_id, self.review["id"])])

    def test_workflow_history_shows_only_necessary_details_to_the_owner(self):
        order_id = self.create()["id"]
        self.store.workflow_store.checkpoint(WorkflowCheckpoint(
            id="history-cp", work_order_id=order_id, status="execution_returned",
            position=1, payload={"answer": "test-private-payload"},
        ))
        self.store.workflow_store.record_transition(WorkflowTransition(
            id="history-step", work_order_id=order_id, actor="Operatore",
            target_status="verified", evidence=("test-private-evidence",), reason="Confermato",
        ))
        path = f"/api/workflow/state?workOrderId={order_id}"
        for query in ("", "&summary=1"):
            self.assertEqual(self.request("GET", path + query, token="test-operator-token")[0], 403)
        self.assertEqual(self.request("GET", "/api/workflow/state", token="test-operator-token")[0], 403)

        status, summary = self.request("GET", path + "&summary=1")
        self.assertEqual(status, 200, summary)
        self.assertEqual(set(summary), {"checkpoints", "transitions"})
        self.assertEqual(summary["checkpoints"][0]["position"], 1)
        self.assertEqual(summary["transitions"][0]["reason"], "Confermato")
        self.assertNotIn("test-private-", json.dumps(summary))
        status, raw = self.request("GET", path)
        self.assertEqual(status, 200, raw)
        self.assertIn("test-private-payload", json.dumps(raw))

    def test_confidential_legacy_orders_are_not_in_an_operators_contract_list(self):
        def add(order_id, classification):
            self.store.contracts.save(WorkOrder(
                id=order_id, project_id="progetto", requesting_office=Office.DIRECTION,
                owning_office=Office.CONTENT, responsible_role="operatore",
                objective="Dimostrazione", acceptance_criteria=("esito",),
                required_evidence=("verifica",), risk_level=RiskLevel.LOW,
                data_classification=classification,
            ))

        add("visibile", DataClassification.PUBLIC)
        add("riservato", DataClassification.CONFIDENTIAL)
        path = "/api/contracts/work-order"
        status, result = self.request("GET", path, token="test-operator-token")
        self.assertEqual(status, 200, result)
        self.assertEqual([o["id"] for o in result["contracts"]], ["visibile"])
        self.assertEqual(self.request("GET", path + "/riservato", token="test-operator-token")[0], 404)
        self.assertEqual(self.request("GET", path + "/riservato")[0], 200)

    def test_listing_shows_last_execution_not_later_non_execution_checkpoint(self):
        order_id = self.create()["id"]
        workflow = self.store.workflow_store
        claim, fresh = workflow.begin_work_execution(order_id)
        self.assertTrue(fresh)
        workflow.checkpoint(WorkflowCheckpoint(
            id="cp-unrelated", work_order_id=order_id, status="audit",
            position=claim.position + 1, payload={"private": "do-not-export"},
        ))
        status, board = self.request("GET", BASE)
        self.assertEqual(status, 200)
        row = next(o for o in board["orders"] if o["id"] == order_id)
        self.assertEqual(row["lastExecution"], {
            "status": "execution_running", "position": claim.position,
            "recordedAt": claim.created_at,
        })
        workflow.checkpoint(WorkflowCheckpoint(
            id="cp-finished", work_order_id=order_id, status="execution_succeeded",
            position=claim.position + 2, payload={"private": "do-not-export"},
        ))
        status, board = self.request("GET", BASE)
        self.assertEqual(status, 200)
        row = next(o for o in board["orders"] if o["id"] == order_id)
        self.assertEqual(row["lastExecution"]["status"], "execution_succeeded")
        self.assertNotIn("do-not-export", json.dumps(board))
        self.assertEqual(self.request("GET", BASE, token="test-operator-token")[0], 403)

    def test_refuses_unauthorized_requests_and_external_or_same_agent(self):
        order = self.create()
        for agent in (self.writer, self.outside):
            self.assertEqual(self.propose(order, agent)[0], 400)
        for token in ("", "test-operator-token"):
            self.assertIn(self.request("GET", BASE, token=token)[0], {401, 403})
            self.assertIn(self.request("POST", BASE, {}, token=token)[0], {401, 403})
            self.assertIn(
                self.request("GET", "/api/contracts/execution-work-order", token=token)[0],
                {401, 403},
            )
        path = "/api/contracts/execution-work-order/" + order["id"]
        self.assertEqual(self.request("GET", path, token="test-operator-token")[0], 403)

    def test_target_disabled_after_proposal_keeps_original_assignment(self):
        order = self.create()
        status, proposed = self.propose(order, self.review)
        self.assertEqual(status, 201, proposed)
        self.assertTrue(re.fullmatch(r"msg_[a-f0-9]+", proposed["proposalId"]))
        self.store.update_agent(self.review["id"], enabled=False)
        path = BASE + "/" + proposed["proposalId"] + "/decide"
        self.assertEqual(self.request("POST", path, {"azione": "accetta"})[0], 409)
        self.assertEqual(self.runtime.work_orders.get(order["id"]).assigned_agent, self.writer["id"])

    def test_review_from_an_old_tab_cannot_act_even_if_the_reviewer_is_reassigned(self):
        token = "test-operator-token"
        status, response = self.request("POST", "/api/dogfood/create", {
            "branch": "feat/revision", "description": "Correzione layout",
        }, token=token)
        self.assertEqual(status, 200, response)
        cid = response["change"]["id"]

        def step(action, **payload):
            return self.request("POST", "/api/dogfood/step", {"id": cid, "action": action, **payload},
                                token=token if action in {"branch", "reviewer"} else "test-owner-token")

        self.assertEqual(step("branch")[0], 200)
        code, initial = step("reviewer", reviewer=self.admin["username"])
        self.assertEqual(code, 200, initial)
        code, refreshed = step("reviewer", reviewer=self.admin["username"])
        self.assertEqual(code, 200, refreshed)
        code, conflict = step("review", approved=True, revision=initial["change"]["revision"])
        self.assertEqual(code, 409, conflict)
        self.assertIn("Rileggi", conflict["error"])
        self.assertEqual(self.store.dogfood.get(cid).stage, "branched")
        self.assertEqual(step("review", approved=True, revision=refreshed["change"]["revision"])[0], 200)

    def test_review_detects_an_update_between_permission_check_and_write(self):
        code, response = self.request("POST", "/api/dogfood/create", {
            "branch": "feat/race", "description": "Correzione layout",
        }, token="test-operator-token")
        self.assertEqual(code, 200, response)
        cid = response["change"]["id"]
        dogfood = self.store.dogfood
        original_step = dogfood.step
        original_step(cid, "branch")
        original_step(cid, "reviewer", reviewer=self.admin["username"])

        def racing_step(change_id, action, **payload):
            original_step(cid, "reviewer", reviewer=self.admin["username"])
            return original_step(change_id, action, **payload)

        with patch.object(dogfood, "step", side_effect=racing_step):
            code, conflict = self.request("POST", "/api/dogfood/step", {
                "id": cid, "action": "review", "approved": True,
            })
        self.assertEqual(code, 409, conflict)
        self.assertEqual(dogfood.get(cid).stage, "branched")

    def test_dogfood_records_real_measurements_and_authenticated_approver(self):
        user_token = "test-operator-token"
        status, response = self.request("POST", "/api/dogfood/create", {
            "branch": "feat/test", "description": "Correzione del layout", "author": "untrusted",
        }, token=user_token)
        self.assertEqual(status, 200, response)
        item = response["change"]
        self.assertEqual(item["author"], self.operator["username"])

        def step(action, token=user_token, **data):
            return self.request("POST", "/api/dogfood/step", {
                "id": item["id"], "action": action, **data,
            }, token=token)

        self.assertEqual(step("branch")[0], 200)
        self.assertEqual(step("reviewer", reviewer=self.admin["username"])[0], 200)
        self.assertEqual(step("review", approved=True, reviewer=self.admin["username"])[0], 403)
        self.assertEqual(step("review", token="test-owner-token", approved="yes")[0], 400)
        self.assertEqual(step("review", token="test-owner-token", approved=True)[0], 200)
        self.assertEqual(step("stage")[0], 200)
        for before, after in (({}, {}), ({"p95": float("nan")}, {"p95": 2}),
                              ({"p95": 2}, {"unrelated": 1}), ({"p95": True}, {"p95": 2})):
            self.assertEqual(step("metrics", baseline=before, variant=after, reference="run.md")[0], 400)
        self.assertEqual(step("metrics", baseline={"p95": 120}, variant={"p95": 101})[0], 400)
        status, measured = step("metrics", baseline={"p95": 120}, variant={"p95": 101}, reference="run.md")
        self.assertEqual(status, 200, measured)
        self.assertEqual(measured["change"]["measurementRef"], "run.md")
        self.assertEqual(step("approve", approver=self.admin["username"])[0], 403)
        self.assertEqual(
            self.request("GET", "/api/contracts/dogfood-change/" + item["id"], token=user_token)[0],
            403,
        )
        status, approved = step("approve", token="test-owner-token", approver="ignored-name")
        self.assertEqual(status, 200, approved)
        self.assertEqual(approved["change"]["approver"], self.admin["username"])
        self.assertEqual(approved["change"]["stage"], "approved")
