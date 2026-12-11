"""T-008b, punto 4: le 4 rotte `/api/behavior/*` viste dall'HTTP reale.

`PUT` e' solo del proprietario (come le altre rotte cosi' in `server.py`,
`is_admin()`), e la registra nel registro firmato (`STORE.note_action` scrive
sia in `audit` sia nel `ledger` che non si riscrive). `GET` elenco/dettaglio e
`POST /api/behavior/resolve` sono lette da chiunque abbia un token valido.
"""

from __future__ import annotations

import inspect
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

from ryzhuk_os import behavior_profiles  # noqa: E402

_TASK_ID = "http_test_task"

_TASK_PROFILE = {
    "name": "HTTP Test Task",
    "scope": "task",
    "version": "1.0.0",
    "research_depth": "normal",
    "code_reuse_aggressiveness": "normal",
    "local_first": False,
    # Piu' permissivo del profilo globale del proprietario (budget_limited):
    # deve restare clampato, e l'origine riportata deve tornare "global".
    "paid_api_policy": "allowed",
    "confirmation_mode": "risky_only",
    "risk_tolerance": "normal",
    "speed_vs_quality": "balanced",
    "documentation_level": "normal",
    "testing_level": "normal",
    "search_sources": "allowlist",
    "sandbox_required": False,
    "reuse_requires_owner_confirmation": False,
    # Piu' stretto del globale (15): deve vincere lui, origine "task".
    "max_sources_per_task": 3,
    "max_estimated_cost": 5.0,
    "stop_when_uncertain": False,
}


def _isolated_profiles(case) -> Path:
    """Il registro dei profili in una cartella temporanea, mai in `data/` del repo.

    Le funzioni del registro hanno la cartella come argomento di default; qui
    ricevono quella temporanea quando il chiamante (il server) non la passa.
    """
    folder = Path(tempfile.mkdtemp()) / "profiles"
    case.addCleanup(shutil.rmtree, folder.parent, True)
    for name in ("list_profiles", "get_profile", "save_profile"):
        original = getattr(behavior_profiles, name)
        signature = inspect.signature(original)

        def in_folder(*args, _original=original, _signature=signature, **kwargs):
            bound = _signature.bind_partial(*args, **kwargs)
            bound.arguments.setdefault("dest_dir", folder)
            return _original(*bound.args, **bound.kwargs)

        patcher = mock.patch.object(behavior_profiles, name, in_folder)
        patcher.start()
        case.addCleanup(patcher.stop)
    return folder / f"{_TASK_ID}.json"


# Il profilo globale del proprietario (`data/behavior/owner_default.json`) non
# viene mai seminato con un default: e' un file che il proprietario scrive di
# persona (su una macchina appena clonata semplicemente non c'e' ancora). I
# test che devono risolvere l'ereditarieta' non possono dipendere da quel file
# reale (ne' leggerlo se c'e' gia', ne' scriverci sopra e rischiare di
# alterare i dati veri sulla macchina del proprietario): sostituiscono
# `behavior_profile.load_owner_profile` con questo profilo isolato solo per la
# durata del test.
_GLOBAL_OWNER_PROFILE = {
    "profile_id": "owner_default",
    "name": "Owner Default (fixture di test)",
    "scope": "global",
    "version": "1.0.0",
    "research_depth": "normal",
    "code_reuse_aggressiveness": "normal",
    "local_first": False,
    "paid_api_policy": "budget_limited",
    "confirmation_mode": "risky_only",
    "risk_tolerance": "normal",
    "speed_vs_quality": "balanced",
    "documentation_level": "normal",
    "testing_level": "normal",
    "search_sources": "allowlist",
    "sandbox_required": False,
    "reuse_requires_owner_confirmation": False,
    "max_sources_per_task": 15,
    "max_estimated_cost": 50.0,
    "stop_when_uncertain": False,
}


class TestBehaviorProfilesPutIsOwnerOnly(ServerCase):
    def setUp(self) -> None:
        self.profile_path = _isolated_profiles(self)

    def test_put_without_a_token_is_refused(self):
        status, body = self.call(
            "PUT", f"/api/behavior/profiles/{_TASK_ID}", _TASK_PROFILE, token=False
        )
        self.assertEqual(status, 403)

    def test_put_by_staff_is_refused(self):
        self.server_module._ensure_admin()
        self.call(
            "POST",
            "/api/users",
            {"username": "staff_t008b", "password": "pw", "role": "operator"},
        )
        _, login = self.call(
            "POST",
            "/api/login",
            {"username": "staff_t008b", "password": "pw"},
            token=False,
        )
        session = login["token"]
        status, body = self.call(
            "PUT", f"/api/behavior/profiles/{_TASK_ID}", _TASK_PROFILE, token=session
        )
        self.assertEqual(status, 403)
        self.assertIn("proprietario", body["error"])
        self.assertFalse(self.profile_path.exists())

    def test_put_by_the_owner_is_accepted_and_signed(self):
        status, body = self.call("PUT", f"/api/behavior/profiles/{_TASK_ID}", _TASK_PROFILE)
        self.assertEqual(status, 200)
        self.assertEqual(body["profile"]["profile_id"], _TASK_ID)
        self.assertTrue(self.profile_path.exists())  # nella cartella temporanea, non in data/
        rows = self.server_module.STORE.audit(kind="behavior_profile")
        self.assertTrue(rows)
        self.assertEqual(rows[0]["outcome"], "salvato")
        self.assertIn(_TASK_ID, rows[0]["detail"])


class TestBehaviorProfilesReadRoutes(ServerCase):
    def setUp(self) -> None:
        self.profile_path = _isolated_profiles(self)
        status, _ = self.call("PUT", f"/api/behavior/profiles/{_TASK_ID}", _TASK_PROFILE)
        assert status == 200

    def test_the_list_includes_the_saved_profile(self):
        status, body = self.call("GET", "/api/behavior/profiles")
        self.assertEqual(status, 200)
        ids = {p["profile_id"] for p in body["profiles"]}
        self.assertIn(_TASK_ID, ids)

    def test_the_detail_matches_what_was_saved(self):
        status, body = self.call("GET", f"/api/behavior/profiles/{_TASK_ID}")
        self.assertEqual(status, 200)
        self.assertEqual(body["profile"]["max_sources_per_task"], 3)

    def test_an_unknown_profile_is_a_404(self):
        status, body = self.call("GET", "/api/behavior/profiles/non_esiste")
        self.assertEqual(status, 404)

    def test_resolve_reports_the_origin_of_each_field(self):
        with mock.patch(
            "ryzhuk_os.behavior_profile.load_owner_profile",
            return_value=_GLOBAL_OWNER_PROFILE,
        ):
            status, body = self.call("POST", "/api/behavior/resolve", {"taskProfileId": _TASK_ID})
        self.assertEqual(status, 200)
        origins = body["origins"]
        # Il task voleva paid_api_policy="allowed", piu' permissivo del
        # globale ("budget_limited"): resta clampato dal globale.
        self.assertEqual(body["parameters"]["paid_api_policy"], "budget_limited")
        self.assertEqual(origins["paid_api_policy"], "global")
        # Il task voleva un tetto di fonti piu' stretto del globale: vince lui.
        self.assertEqual(body["parameters"]["max_sources_per_task"], 3)
        self.assertEqual(origins["max_sources_per_task"], "task")


if __name__ == "__main__":
    import unittest

    unittest.main()
