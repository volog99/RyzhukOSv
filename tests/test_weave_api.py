"""API locali di Weave (SPEC 002 §3, §8, §10; SPEC 003 §8): busta stabile, permessi, audit, Gate."""

from __future__ import annotations

import base64

from ryzhuk_os.contracts.weave import WeaveResponse
from ryzhuk_os.gate import Gate
from ryzhuk_os.weave_api import ERROR_CODES, ROUTES, WeaveApi, gate_approval
from tests.weave_live_support import SRC, LiveCase, agent

NEW_SRC = SRC.replace("return 1", "return 10")


class ApiCase(LiveCase):
    def setUp(self):
        super().setUp()
        self.answers = []  # risposte della persona alle richieste del Gate

        def publish(event):
            if event.get("kind") == "approvalNeeded":
                ok = self.answers.pop(0) if self.answers else False
                self.approvals.answer(event["request"]["id"], ok)

        self.approvals = Gate(self.store, publish)
        self.ws.close()
        self.ws = self.open(approval_check=gate_approval(self.approvals, owners=("capo",)))
        self.api = WeaveApi(self.ws)
        self.head = self.project()

    def call(self, method, path, who=None, body=None, query=None):
        out = self.api.handle(method, path, who or self.a, body=body, query=query)
        # ogni risposta rispetta il contratto registrato della busta (rz.data.weave_response)
        self.assertEqual(WeaveResponse.from_dict(out).to_dict(), out)
        return out

    def ok(self, *args, **kw):
        out = self.call(*args, **kw)
        self.assertTrue(out["ok"], out)
        return out["data"]

    def err(self, *args, **kw):
        out = self.call(*args, **kw)
        self.assertFalse(out["ok"], out)
        return out["error"]

    def propose(self, who=None, key="k1", text=NEW_SRC):
        body = {
            "project_id": "p",
            "task_id": "T",
            "base_revision": self.head,
            "intent": "cambia f",
            "writes": {"m.py": text},
            "idempotency_key": key,
            "tests": ["ok"],
        }
        return self.ok("POST", "/v1/weave/transactions", who, body=body)


class TestFlow(ApiCase):
    def test_from_request_to_new_head(self):
        """SPEC 002 §8: sessione, claim, proposta, composizione, verifica, approvazione, CAS."""
        session = self.ok("POST", "/v1/weave/sessions", body={"project_id": "p", "task_id": "T"})
        self.assertEqual(session["head_revision"], self.head)
        claim = self.ok(
            "POST",
            "/v1/weave/claims",
            body={
                "project_id": "p",
                "resource": "m.py::f",
                "mode": "EDIT_EXCLUSIVE",
                "task_id": "T",
            },
        )
        self.ok(
            "POST",
            f"/v1/weave/claims/{claim['claim_id']}/heartbeat",
            body={"fencing_token": claim["fencing_token"]},
        )
        tid = self.propose()["transaction_id"]
        self.assertEqual(
            self.ok("POST", f"/v1/weave/transactions/{tid}/reconcile")["status"], "CANDIDATE"
        )
        verified = self.ok("POST", f"/v1/weave/transactions/{tid}/verify", self.checker)
        self.assertEqual(verified["state"], "VERIFIED")
        self.answers.append(True)
        approved = self.ok(
            "POST", f"/v1/weave/transactions/{tid}/approve", self.boss, body={"approved_by": "capo"}
        )
        self.assertEqual(approved["state"], "APPROVED")
        promoted = self.ok(
            "POST", f"/v1/weave/transactions/{tid}/promote", body={"expected_head": self.head}
        )
        new_head = self.ok("GET", "/v1/weave/projects/p/head")["head"]
        self.assertNotEqual(new_head, self.head)
        self.assertEqual(promoted["head"], new_head)
        diff = self.ok(
            "GET", "/v1/weave/projects/p/diff", query={"from": self.head, "to": new_head}
        )
        self.assertEqual([c["path"] for c in diff["changes"]], ["m.py"])
        self.assertIn("+    return 10", diff["changes"][0]["diff"])
        detail = self.ok("GET", f"/v1/weave/transactions/{tid}")
        self.assertEqual(detail["state"], "PROMOTED")
        self.assertTrue(detail["receipts"])
        kinds = [e["kind"] for e in self.ok("GET", "/v1/weave/projects/p/events")["events"]]
        self.assertIn("head.promoted", kinds)
        audit = self.ok("GET", "/v1/weave/audit", query={"project_id": "p"})
        self.assertEqual(audit["promotions"][-1]["transaction_id"], tid)
        # ogni azione passa dal permesso e lascia una riga nel registro (audit)
        rows = self.store.audit(limit=500, kind="weave_scrittura")
        self.assertTrue(any("promuove" in r["detail"] or tid in r["detail"] for r in rows))

    def test_snapshot_and_manifest(self):
        snap = self.ok("GET", "/v1/weave/projects/p/snapshot")
        self.assertEqual(snap["head"], self.head)
        self.assertIn("m.py", snap["manifest"])
        manifest = self.ok("GET", f"/v1/weave/projects/p/manifest/{self.head}")
        self.assertEqual(set(manifest["manifest"]), {"m.py", "README.md"})

    def test_transactions_are_idempotent(self):
        first = self.propose(key="same")["transaction_id"]
        self.assertEqual(self.propose(key="same")["transaction_id"], first)

    def test_binary_writes_and_deletions(self):
        body = {
            "project_id": "p",
            "task_id": "T",
            "base_revision": self.head,
            "intent": "binario e cancellazione",
            "writes": {
                "b.bin": {"base64": base64.b64encode(b"\x01\x02").decode()},
                "README.md": None,
            },
            "idempotency_key": "bin",
        }
        tid = self.ok("POST", "/v1/weave/transactions", body=body)["transaction_id"]
        self.assertEqual(
            self.ok("GET", f"/v1/weave/transactions/{tid}")["writes"]["README.md"], None
        )

    def test_the_receipt_log_is_readable_and_masked(self):
        tid = self.propose()["transaction_id"]
        self.ok("POST", f"/v1/weave/transactions/{tid}/reconcile")
        self.ok("POST", f"/v1/weave/transactions/{tid}/verify", self.checker)
        receipt = self.ok("GET", f"/v1/weave/transactions/{tid}")["receipts"][0]
        log = self.ok("GET", f"/v1/weave/transactions/{tid}/receipts/{receipt['receipt_id']}/log")
        self.assertTrue(log["text"])
        self.assertEqual(log["log_sha"], receipt["log_sha"])

    def test_plan_and_agent_selection(self):
        body = {
            "mode": "auto",
            "tasks": [{"task_id": "T1", "role": "dev"}],
            "agents": [{"agent_id": "a", "roles": ["dev"]}, {"agent_id": "b", "roles": ["test"]}],
        }
        plan = self.ok("POST", "/v1/weave/tasks/plan", body=body)
        self.assertEqual(plan["assignments"][0]["agent_id"], "a")
        body["mode"] = "manual"
        body["explicit"] = {"T1": "a"}
        chosen = self.ok("POST", "/v1/weave/agents/select", body=body)
        self.assertEqual(chosen["assignments"][0]["selected_by"], "owner")

    def test_conflicts_listed_and_resolved_by_withdrawal(self):
        first = self.propose(key="x")["transaction_id"]
        other = self.propose(self.b, key="y", text=SRC.replace("return 1", "return 99"))
        self.ok("POST", f"/v1/weave/transactions/{first}/reconcile")
        self.ok("POST", f"/v1/weave/transactions/{first}/verify", self.checker)
        self.answers.append(True)
        self.ok(
            "POST",
            f"/v1/weave/transactions/{first}/approve",
            self.boss,
            body={"approved_by": "capo"},
        )
        self.ok("POST", f"/v1/weave/transactions/{first}/promote")
        self.call("POST", f"/v1/weave/transactions/{other['transaction_id']}/reconcile", self.b)
        listed = self.ok("GET", "/v1/weave/conflicts", query={"project_id": "p"})["conflicts"]
        self.assertEqual([c["transaction_id"] for c in listed], [other["transaction_id"]])
        resolved = self.ok(
            "POST",
            f"/v1/weave/conflicts/{other['transaction_id']}/resolve",
            self.b,
            body={"action": "withdraw"},
        )
        self.assertEqual(resolved["state"], "CANCELLED")
        self.assertEqual(
            self.ok("GET", "/v1/weave/conflicts", query={"project_id": "p"})["conflicts"], []
        )

    def test_feature_stores_the_spec(self):
        out = self.ok(
            "POST",
            "/v1/weave/features",
            self.boss,
            body={"project_id": "p", "spec_id": "S1", "text": "R1"},
        )
        self.assertTrue(out["spec_hash"].startswith("sha256:"))


class TestErrors(ApiCase):
    def assert_stable(self, error, code):
        self.assertEqual(error["code"], code)
        self.assertIn(error["code"], ERROR_CODES)
        self.assertIsInstance(error["retryable"], bool)
        self.assertTrue(error["correlation_id"])
        self.assertNotRegex(
            error["message"], r"[A-Z]\w*(Error|Exception)"
        )  # niente nomi di eccezioni

    def test_no_permission_is_policy_denied_and_audited(self):
        stranger = agent("x", allowed=False)
        error = self.err("GET", "/v1/weave/projects/p/head", stranger)
        self.assert_stable(error, "POLICY_DENIED")
        rows = self.store.audit(limit=50, kind="weave_scrittura")
        self.assertTrue(any(r["outcome"] == "rifiutato" and r["agentId"] == "x" for r in rows))

    def test_unknown_route_and_method(self):
        self.assert_stable(self.err("GET", "/v1/weave/nothing"), "NOT_FOUND")
        self.assert_stable(self.err("DELETE", "/v1/weave/claims"), "NOT_FOUND")

    def test_empty_values_do_not_break(self):
        for body in (None, {}, {"project_id": ""}, {"writes": {}}, {"writes": "x"}):
            with self.subTest(body=body):
                error = self.err("POST", "/v1/weave/transactions", body=body)
                self.assert_stable(error, error["code"])
        self.assert_stable(self.err("POST", "/v1/weave/sessions", body={}), "INVALID_REQUEST")
        self.assert_stable(self.err("GET", "/v1/weave/projects//head"), "NOT_FOUND")
        self.assert_stable(
            self.err("POST", "/v1/weave/tasks/plan", body={"mode": "x"}), "INVALID_REQUEST"
        )
        self.assert_stable(
            self.err("GET", "/v1/weave/projects/p/events", query={"after": "x"}), "INVALID_REQUEST"
        )
        self.assertFalse(self.api.handle("GET", "/v1/weave/projects/p/head", {})["ok"])

    def test_head_moved_is_retryable(self):
        tid = self.propose()["transaction_id"]
        self.ok("POST", f"/v1/weave/transactions/{tid}/reconcile")
        self.ok("POST", f"/v1/weave/transactions/{tid}/verify", self.checker)
        self.answers.append(True)
        self.ok(
            "POST", f"/v1/weave/transactions/{tid}/approve", self.boss, body={"approved_by": "capo"}
        )
        error = self.err(
            "POST", f"/v1/weave/transactions/{tid}/promote", body={"expected_head": "rev-x"}
        )
        self.assert_stable(error, "HEAD_MOVED")
        self.assertTrue(error["retryable"])

    def test_approval_refused_by_the_person(self):
        tid = self.propose()["transaction_id"]
        self.ok("POST", f"/v1/weave/transactions/{tid}/reconcile")
        self.ok("POST", f"/v1/weave/transactions/{tid}/verify", self.checker)
        self.answers.append(False)
        error = self.err(
            "POST", f"/v1/weave/transactions/{tid}/approve", self.boss, body={"approved_by": "capo"}
        )
        self.assert_stable(error, "APPROVAL_REQUIRED")
        # chi non e' fra i proprietari non approva nemmeno se la persona dice sì
        self.answers.append(True)
        error = self.err(
            "POST", f"/v1/weave/transactions/{tid}/approve", self.boss, body={"approved_by": "b2"}
        )
        self.assert_stable(error, "APPROVAL_REQUIRED")

    def test_details_are_sanitized(self):
        error = self.api.error_envelope(
            "GATE_FAILED", "x", details={"log": "mail mario.rossi@example.com " + "a" * 900, "n": 3}
        )
        self.assertNotIn("mario.rossi@example.com", error["details"]["log"])
        self.assertLessEqual(len(error["details"]["log"]), 500)
        self.assertEqual(error["details"]["n"], 3)

    def test_unexpected_failure_is_masked(self):
        def broken(*_a, **_k):
            raise RuntimeError("C:/segreto/percorso interno")

        self.ws.head = broken
        error = self.err("GET", "/v1/weave/projects/p/head")
        self.assert_stable(error, "INTERNAL")
        self.assertNotIn("segreto", str(error))


class TestRoutes(ApiCase):
    def test_spec_003_routes_are_all_there(self):
        wanted = {
            ("POST", "/v1/weave/sessions"),
            ("GET", "/v1/weave/projects/{id}/head"),
            ("GET", "/v1/weave/projects/{id}/manifest/{rev}"),
            ("POST", "/v1/weave/claims"),
            ("POST", "/v1/weave/claims/{id}/heartbeat"),
            ("POST", "/v1/weave/transactions"),
            ("GET", "/v1/weave/transactions/{id}"),
            ("POST", "/v1/weave/transactions/{id}/verify"),
            ("POST", "/v1/weave/transactions/{id}/promote"),
            ("GET", "/v1/weave/projects/{id}/events"),
            ("GET", "/v1/weave/projects/{id}/diff"),
            # SPEC 002 §10
            ("POST", "/v1/weave/features"),
            ("POST", "/v1/weave/tasks/plan"),
            ("POST", "/v1/weave/agents/select"),
            ("GET", "/v1/weave/projects/{id}/snapshot"),
            ("GET", "/v1/weave/conflicts"),
            ("POST", "/v1/weave/conflicts/{id}/resolve"),
            ("GET", "/v1/weave/audit"),
        }
        self.assertLessEqual(wanted, {(m, p) for m, p, _ in ROUTES})

    def test_spec_003_error_codes_are_stable(self):
        for code in (
            "STALE_BASE", "CLAIM_EXPIRED", "FENCING_REJECTED", "POLICY_DENIED", "SPEC_STALE",
            "DEPENDENCY_CHANGED", "CONFLICT_UNRESOLVED", "GATE_FAILED", "RECEIPT_MISMATCH",
            "APPROVAL_REQUIRED", "HEAD_MOVED", "BUDGET_EXCEEDED", "INVALID_PATH",
            "UNSUPPORTED_FILE_TYPE",
        ):  # fmt: skip
            self.assertIn(code, ERROR_CODES)
