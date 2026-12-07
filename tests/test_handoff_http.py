"""Authenticated HTTP path used by the handoff panel; no provider calls."""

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
from ryzhuk_os.governed_runtime import GovernedAgentRuntime
from ryzhuk_os.store import Store

BASE = "/api/operating/handoffs"


class HandoffHttpTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "handoffs.sqlite")
        if hasattr(self.store, "close"):
            self.addCleanup(self.store.close)
        self.runtime = GovernedAgentRuntime(self.store.contracts)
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

    def create(self):
        status, result = self.request("POST", BASE + "/order", {
            "titolo": "Guida", "obiettivo": "Preparare una guida",
            "agente": self.writer["id"],
        })
        self.assertEqual(status, 201, result)
        return result["order"]

    def propose(self, order, agent):
        return self.request("POST", BASE, {
            "incarico": order["id"], "destinatario": agent["id"],
            "riepilogo": "Prima versione", "riferimento": "guida.md",
            "prossimo passo": "Controlla l’esempio",
        })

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
