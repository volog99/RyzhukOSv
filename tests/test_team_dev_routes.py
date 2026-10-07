"""T-044a: rotte HTTP dell'auto-sviluppo (solo proprietario). L'Ollama finto entra da
`role_eval.default_ask`, come nelle rotte della valutazione per ruolo."""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

from ryzhuk_os import local_model_profile as lmp  # noqa: E402
from ryzhuk_os import role_eval, team_dev  # noqa: E402

PID = "qwen2-5-coder-7b"
ROWS = role_eval.load_set("code")
ORDER = {r["question"]: i for i, r in enumerate(ROWS)}


def _fake(model, question, *, param_overrides=None, **_kw):
    index = ORDER[question]
    frac = 0.9 if param_overrides else 0.5
    if index < int(len(ROWS) * frac):
        row = ROWS[index]
        return " ".join(
            g.split("|")[0].strip() for g in row["must_include_any_of_each"]
        )
    return "zzz"


class TeamDevRoutesCase(ServerCase):
    def setUp(self):
        from ryzhuk_os import server as server_module

        self.server_module = server_module
        tmp = Path(tempfile.mkdtemp())
        self._orig = (
            lmp.DEFAULT_ARCHIVE_DIR,
            role_eval.DEFAULT_REPORTS_DIR,
            team_dev.DEFAULT_DATA_DIR,
        )
        lmp.DEFAULT_ARCHIVE_DIR = tmp / "local_models"
        role_eval.DEFAULT_REPORTS_DIR = tmp / "reports"
        team_dev.DEFAULT_DATA_DIR = tmp / "team_dev"
        self.addCleanup(self._restore)
        lmp.save_profile(
            {
                "id": PID,
                "ollama_tag": "qwen2.5-coder:7b",
                "enabled": True,
                "roles": {"assigned": ["code"]},
                "generation": {"num_ctx": 8192},
                "limits": {},
                "quality": {"min_score": 0.8},
            },
            dest_dir=lmp.DEFAULT_ARCHIVE_DIR,
        )
        role_eval.run_role_eval(
            PID, "code", ask=lambda m, q, **k: "zzz", dest_dir=lmp.DEFAULT_ARCHIVE_DIR
        )

    def _restore(self):
        (
            lmp.DEFAULT_ARCHIVE_DIR,
            role_eval.DEFAULT_REPORTS_DIR,
            team_dev.DEFAULT_DATA_DIR,
        ) = self._orig

    def _operator_token(self) -> str:
        self.server_module._ensure_admin()
        self.call(
            "POST",
            "/api/users",
            {"username": "oper44", "password": "pw", "role": "operator"},
        )
        _s, body = self.call(
            "POST", "/api/login", {"username": "oper44", "password": "pw"}, token=False
        )
        return body["token"]

    def _profile_bytes(self) -> bytes:
        return (lmp.DEFAULT_ARCHIVE_DIR / f"{PID}.json").read_bytes()

    def _proposal_id(self) -> str:
        status, body = self.call("POST", "/api/team-dev/propose", {})
        self.assertEqual(status, 200, body)
        return body["created"][0]["id"]

    def _wait(self, proposal_id: str, want: str) -> dict:
        for _ in range(200):
            _s, body = self.call("GET", f"/api/team-dev/proposals/{proposal_id}")
            if body["proposal"]["status"] == want:
                return body["proposal"]
            time.sleep(0.05)
        self.fail(f"stato {want} non raggiunto: {body['proposal']['status']}")

    def test_all_routes_forbidden_without_owner(self):
        operator = self._operator_token()
        pid = "tp-000000000000"
        calls = [
            ("GET", "/api/team-dev/observation", None),
            ("GET", "/api/team-dev/settings", None),
            ("PUT", "/api/team-dev/settings", {"enabled": True}),
            ("POST", "/api/team-dev/propose", {}),
            ("GET", "/api/team-dev/proposals", None),
            ("GET", f"/api/team-dev/proposals/{pid}", None),
            ("POST", f"/api/team-dev/proposals/{pid}/experiment", {}),
            ("POST", f"/api/team-dev/proposals/{pid}/apply", {"approvedByOwner": True}),
            ("POST", f"/api/team-dev/proposals/{pid}/undo", {}),
            ("POST", f"/api/team-dev/proposals/{pid}/reject", {}),
        ]
        for method, path, body in calls:
            for token in (False, operator):
                self.assertEqual(
                    self.call(method, path, body, token=token)[0], 403, (method, path)
                )
        self.assertFalse((team_dev.DEFAULT_DATA_DIR / "settings.json").exists())

    def test_observation_settings_and_propose(self):
        status, body = self.call("GET", "/api/team-dev/observation")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["observation"]["attention"][0]["flags"], ["weak"])
        status, body = self.call("GET", "/api/team-dev/settings")
        self.assertEqual((status, body["settings"]["enabled"]), (200, False))
        self.assertEqual(
            self.call("PUT", "/api/team-dev/settings", {"min_gain": 5})[0], 400
        )
        status, body = self.call(
            "PUT", "/api/team-dev/settings", {"enabled": True, "why": "prova"}
        )
        self.assertEqual((status, body["settings"]["enabled"]), (200, True))
        _s, first = self.call("POST", "/api/team-dev/propose", {})
        _s, second = self.call("POST", "/api/team-dev/propose", {})
        self.assertEqual(len(first["created"]), 5)
        self.assertEqual((len(second["created"]), len(second["existing"])), (0, 5))
        status, listed = self.call("GET", "/api/team-dev/proposals?status=proposed")
        self.assertEqual((status, len(listed["proposals"])), (200, 5))

    def test_experiment_202_then_apply_undo(self):
        proposal_id = self._proposal_id()
        self.call("PUT", "/api/team-dev/settings", {"enabled": True})
        before = self._profile_bytes()
        with mock.patch.object(role_eval, "default_ask", _fake):
            status, body = self.call(
                "POST", f"/api/team-dev/proposals/{proposal_id}/experiment", {}
            )
            self.assertEqual(status, 202, body)
            self.assertEqual(body["status"], "running")
            done = self._wait(proposal_id, "experimented")
        self.assertTrue(done["comparison"]["improved"])
        self.assertEqual(self._profile_bytes(), before)

        for payload in ({}, {"approvedByOwner": False}, {"approvedByOwner": "true"}):
            status, _b = self.call(
                "POST", f"/api/team-dev/proposals/{proposal_id}/apply", payload
            )
            self.assertEqual(status, 400)
        self.assertEqual(self._profile_bytes(), before)
        status, body = self.call(
            "POST",
            f"/api/team-dev/proposals/{proposal_id}/apply",
            {"approvedByOwner": True},
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(body["proposal"]["status"], "applied")
        self.assertEqual(lmp.get_profile(PID, lmp.DEFAULT_ARCHIVE_DIR)["revision"], 2)
        status, body = self.call(
            "POST", f"/api/team-dev/proposals/{proposal_id}/undo", {}
        )
        self.assertEqual((status, body["proposal"]["status"]), (200, "rolled_back"))
        self.assertEqual(self._profile_bytes(), before)

    def test_error_codes(self):
        proposal_id = self._proposal_id()
        missing = "/api/team-dev/proposals/tp-000000000000"
        self.assertEqual(self.call("GET", missing)[0], 404)
        self.assertEqual(self.call("POST", missing + "/experiment", {})[0], 404)
        self.assertEqual(
            self.call("POST", missing + "/apply", {"approvedByOwner": True})[0], 404
        )
        # auto-sviluppo spento: 409, nessun avvio
        status, _b = self.call(
            "POST", f"/api/team-dev/proposals/{proposal_id}/experiment", {}
        )
        self.assertEqual(status, 409)
        # apply su proposta non sperimentata: 409
        status, _b = self.call(
            "POST",
            f"/api/team-dev/proposals/{proposal_id}/apply",
            {"approvedByOwner": True},
        )
        self.assertEqual(status, 409)
        self.assertEqual(
            self.call("POST", f"/api/team-dev/proposals/{proposal_id}/undo", {})[0], 409
        )
        status, body = self.call(
            "POST", f"/api/team-dev/proposals/{proposal_id}/reject", {}
        )
        self.assertEqual((status, body["proposal"]["status"]), (200, "rejected"))
        self.assertEqual(
            self.call("POST", f"/api/team-dev/proposals/{proposal_id}/reject", {})[0],
            409,
        )


if __name__ == "__main__":
    unittest.main()
