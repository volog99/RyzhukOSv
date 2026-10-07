"""T-043a, passo d: rotte HTTP della valutazione per ruolo (solo proprietario).

L'Ollama finto entra dal punto documentato in `server.py`: si sostituisce
`role_eval.default_ask` (mai una chiamata di rete)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

from ryzhuk_os import local_model_profile as lmp  # noqa: E402
from ryzhuk_os import role_eval  # noqa: E402

PID = "qwen2-5-coder-7b"
BASE = f"/api/local-model-profiles/{PID}/role-eval"


def _perfect_ask(model, question, **_kw):
    rows = {r["question"]: r for r in role_eval.load_set("code")}
    return " ".join(
        g.split("|")[0].strip() for g in rows[question]["must_include_any_of_each"]
    )


class RoleEvalRoutesCase(ServerCase):
    def setUp(self):
        from ryzhuk_os import server as server_module

        self.server_module = server_module
        tmp = Path(tempfile.mkdtemp())
        self._orig = (lmp.DEFAULT_ARCHIVE_DIR, role_eval.DEFAULT_REPORTS_DIR)
        lmp.DEFAULT_ARCHIVE_DIR = tmp / "local_models"
        role_eval.DEFAULT_REPORTS_DIR = tmp / "reports"
        self.addCleanup(self._restore)
        self._save(min_score=0.8)

    def _restore(self):
        lmp.DEFAULT_ARCHIVE_DIR, role_eval.DEFAULT_REPORTS_DIR = self._orig

    def _save(self, **quality) -> dict:
        current = lmp.get_profile(PID, lmp.DEFAULT_ARCHIVE_DIR) or {
            "id": PID,
            "ollama_tag": "qwen2.5-coder:7b",
            "enabled": True,
            "roles": {"assigned": ["code"]},
            "generation": {},
            "limits": {},
        }
        return lmp.save_profile(
            {**current, "quality": {**(current.get("quality") or {}), **quality}},
            dest_dir=lmp.DEFAULT_ARCHIVE_DIR,
        )

    def _operator_token(self) -> str:
        self.server_module._ensure_admin()
        self.call(
            "POST",
            "/api/users",
            {"username": "oper43", "password": "pw", "role": "operator"},
        )
        _s, body = self.call(
            "POST", "/api/login", {"username": "oper43", "password": "pw"}, token=False
        )
        return body["token"]

    def _run(self, **body):
        with mock.patch.object(role_eval, "default_ask", _perfect_ask):
            return self.call("POST", BASE, {"role": "code", **body})

    def test_routes_reject_without_owner_token(self):
        operator = self._operator_token()
        calls = [
            ("POST", BASE, {"role": "code"}),
            ("GET", BASE + "/code", None),
            ("POST", BASE + "/code/promote", {"approvedByOwner": True}),
        ]
        for method, path, body in calls:
            for token in (False, operator):
                status, _body = self.call(method, path, body, token=token)
                self.assertEqual(status, 403, (method, path, token))
        self.assertEqual(
            lmp.get_profile(PID, lmp.DEFAULT_ARCHIVE_DIR)["quality"]["status"],
            "candidate",
        )

    def test_run_then_read_report(self):
        status, body = self._run()
        self.assertEqual(status, 200, body)
        self.assertEqual(body["report"]["average"], 1.0)
        self.assertEqual(body["report"]["role"], "code")
        self.assertFalse(body["demoted"])
        status, latest = self.call("GET", BASE + "/code")
        self.assertEqual(status, 200, latest)
        self.assertEqual(latest["report"]["generatedAt"], body["report"]["generatedAt"])
        self.assertEqual(role_eval.validate_report(latest["report"]), [])

    def test_read_without_report_and_bad_inputs(self):
        self.assertEqual(self.call("GET", BASE + "/code")[0], 404)
        self.assertEqual(self.call("GET", BASE + "/general")[0], 400)
        self.assertEqual(self.call("POST", BASE, {"role": "general"})[0], 400)
        self.assertEqual(
            self.call(
                "POST", "/api/local-model-profiles/nope/role-eval", {"role": "code"}
            )[0],
            404,
        )

    def test_vision_run_is_blocked_need_context(self):
        current = lmp.get_profile(PID, lmp.DEFAULT_ARCHIVE_DIR)
        lmp.save_profile(
            {**current, "roles": {"assigned": ["code", "vision"]}},
            dest_dir=lmp.DEFAULT_ARCHIVE_DIR,
        )
        status, body = self.call("POST", BASE, {"role": "vision"})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["report"]["status"], "blocked_need_context")
        self.assertIsNone(body["report"]["average"])

    def test_ollama_down_is_503(self):
        def down(*_a, **_k):
            raise httpx.ConnectError("spento")

        with mock.patch.object(role_eval, "default_ask", down):
            status, body = self.call("POST", BASE, {"role": "code"})
        self.assertEqual(status, 503, body)
        self.assertIsNone(role_eval.latest_report_path(PID, "code"))

    def test_promote_without_approval_is_4xx_and_profile_unchanged(self):
        self._run()
        before = (lmp.DEFAULT_ARCHIVE_DIR / f"{PID}.json").read_bytes()
        for payload in ({}, {"approvedByOwner": False}, {"approvedByOwner": "true"}):
            status, body = self.call("POST", BASE + "/code/promote", payload)
            self.assertEqual(status, 400, body)
        self.assertEqual((lmp.DEFAULT_ARCHIVE_DIR / f"{PID}.json").read_bytes(), before)

    def test_promote_without_report_is_404(self):
        status, _body = self.call(
            "POST", BASE + "/code/promote", {"approvedByOwner": True}
        )
        self.assertEqual(status, 404)

    def test_promote_min_score_zero_is_422(self):
        self._save(min_score=0)
        self._run()
        status, body = self.call(
            "POST", BASE + "/code/promote", {"approvedByOwner": True}
        )
        self.assertEqual(status, 422, body)
        self.assertEqual(
            lmp.get_profile(PID, lmp.DEFAULT_ARCHIVE_DIR)["quality"]["status"],
            "candidate",
        )

    def test_promote_then_demote_via_run(self):
        self._run()
        status, body = self.call(
            "POST", BASE + "/code/promote", {"approvedByOwner": True}
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(body["profile"]["quality"]["status"], "stable")
        self.assertEqual(
            lmp.get_profile(PID, lmp.DEFAULT_ARCHIVE_DIR)["quality"]["status"], "stable"
        )
        with mock.patch.object(role_eval, "default_ask", lambda *a, **k: ""):
            status, body = self.call("POST", BASE, {"role": "code"})
        self.assertEqual(status, 200, body)
        self.assertTrue(body["demoted"])
        self.assertEqual(
            lmp.get_profile(PID, lmp.DEFAULT_ARCHIVE_DIR)["quality"]["status"],
            "recovery",
        )


if __name__ == "__main__":
    unittest.main()
