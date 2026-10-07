"""T-009b: le rotte `/api/code-memory/*` sopra la radice esplicita e il
ciclo di vita riservato al proprietario (correzioni al requisito 2 e al
requisito 6 di RFC-006/T-009)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_code_memory import piece_yaml  # noqa: E402
from test_ryzhuk_os import ServerCase  # noqa: E402


class TestCodeMemoryRootRoute(ServerCase):
    """`POST /api/code-memory/reindex` non indovina mai una cartella."""

    def setUp(self) -> None:
        self._env_backup = os.environ.pop("RYZHUK_OS_CODE_MEMORY_ROOT", None)
        self.addCleanup(self._restore_env)
        self.server_module._ensure_admin()
        # Un'altra prova puo' aver lasciato una radice impostata: si riparte da
        # vuota.
        self.call("POST", "/api/settings", {"key": "code_memory_root", "value": ""})

    def _restore_env(self) -> None:
        if self._env_backup is not None:
            os.environ["RYZHUK_OS_CODE_MEMORY_ROOT"] = self._env_backup
        else:
            os.environ.pop("RYZHUK_OS_CODE_MEMORY_ROOT", None)

    def test_reindex_refuses_explicitly_without_a_configured_root(self):
        status, body = self.call("POST", "/api/code-memory/reindex", {})
        self.assertEqual(status, 400)
        self.assertIn("radice Code Memory non configurata", body["error"])

    def test_reindex_uses_the_environment_variable_as_a_fallback(self):
        root = Path(tempfile.mkdtemp()) / "pieces"
        root.mkdir(parents=True, exist_ok=True)
        os.environ["RYZHUK_OS_CODE_MEMORY_ROOT"] = str(root)
        status, body = self.call("POST", "/api/code-memory/reindex", {})
        self.assertEqual(status, 200)
        self.assertEqual(body["indexed"], 0)

    def test_reindex_uses_the_setting_over_the_environment_variable(self):
        env_root = Path(tempfile.mkdtemp()) / "pieces"
        env_root.mkdir(parents=True, exist_ok=True)
        os.environ["RYZHUK_OS_CODE_MEMORY_ROOT"] = str(env_root)
        setting_root = Path(tempfile.mkdtemp()) / "pieces"
        setting_root.mkdir(parents=True, exist_ok=True)
        piece_id = "rzcm.web.function.t009b_setting_root.v1"
        folder = setting_root / piece_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "piece.yml").write_text(
            piece_yaml(piece_id, "SettingRoot", "function"), encoding="utf-8"
        )
        status, body = self.call(
            "POST",
            "/api/settings",
            {"key": "code_memory_root", "value": str(setting_root)},
        )
        self.assertEqual(status, 200)
        status, body = self.call("POST", "/api/code-memory/reindex", {})
        self.assertEqual(status, 200)
        self.assertEqual(body["indexed"], 1)


class TestCodeMemoryApprovedIsOwnerOnly(ServerCase):
    """T-009b requisito 1: `approved` e' una decisione del solo proprietario,
    come le altre rotte "solo-proprietario" (`is_admin()` in server.py)."""

    def test_a_staff_member_cannot_promote_a_piece_but_the_owner_can(self):
        self.server_module._ensure_admin()
        root = Path(tempfile.mkdtemp()) / "pieces"
        piece_id = "rzcm.web.function.t009b_owner_gate.v1"
        folder = root / piece_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "piece.yml").write_text(
            piece_yaml(piece_id, "OwnerGate", "function", status="tested"),
            encoding="utf-8",
        )
        self.server_module.STORE.code_memory.reindex(root)

        self.call(
            "POST",
            "/api/users",
            {"username": "staff_t009b", "password": "pw", "role": "operator"},
        )
        _, login = self.call(
            "POST",
            "/api/login",
            {"username": "staff_t009b", "password": "pw"},
            token=False,
        )
        session = login["token"]

        status, body = self.call(
            "POST",
            f"/api/code-memory/pieces/{piece_id}/transition",
            {"status": "approved"},
            token=session,
        )
        self.assertEqual(status, 403)
        self.assertIn("proprietario", body["error"])

        status, body = self.call(
            "POST",
            f"/api/code-memory/pieces/{piece_id}/transition",
            {"status": "approved"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "approved")

    def test_a_staff_member_can_still_move_a_piece_through_the_earlier_stages(self):
        """Solo `approved` e' riservata: le altre transizioni restano aperte."""
        self.server_module._ensure_admin()
        root = Path(tempfile.mkdtemp()) / "pieces"
        piece_id = "rzcm.web.function.t009b_staff_stages.v1"
        folder = root / piece_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "piece.yml").write_text(
            piece_yaml(piece_id, "StaffStages", "function", status="draft"),
            encoding="utf-8",
        )
        self.server_module.STORE.code_memory.reindex(root)

        self.call(
            "POST",
            "/api/users",
            {"username": "staff_t009b_2", "password": "pw", "role": "operator"},
        )
        _, login = self.call(
            "POST",
            "/api/login",
            {"username": "staff_t009b_2", "password": "pw"},
            token=False,
        )
        session = login["token"]

        status, body = self.call(
            "POST",
            f"/api/code-memory/pieces/{piece_id}/transition",
            {"status": "sandboxed"},
            token=session,
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "sandboxed")


if __name__ == "__main__":
    unittest.main()
