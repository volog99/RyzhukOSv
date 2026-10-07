"""T-018c2 — rotte `/api/failures/*` (RFC-009 §3.7): nessun catalogo
indovinato, permessi di scrittura, ciclo di vita via API, e il ponte con
`find_error_fix` di Code Memory (requisito 2)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

CATALOG_TEXT = """# Catalogo errori e correzioni

Prima di tentare una soluzione nuova si cerca qui.

| ID | Sintomo | Causa | Fix | Regressione / riferimento |
|---|---|---|---|---|
| ERR-001 | 503 dal gateway AI | container non ricreato | ricreazione su cambio hash | commit `37ed3cc` |
"""


class FailureMemoryRouteCase(ServerCase):
    def setUp(self) -> None:
        self._env_backup = os.environ.pop("RYZHUK_OS_FAILURE_CATALOG_PATH", None)
        self.addCleanup(self._restore_env)
        self.server_module._ensure_admin()
        self.call("POST", "/api/settings", {"key": "failure_catalog_path", "value": ""})
        self.catalog_path = Path(tempfile.mkdtemp()) / "CATALOG.md"
        self.catalog_path.write_text(CATALOG_TEXT, encoding="utf-8")
        self.call(
            "POST",
            "/api/settings",
            {"key": "failure_catalog_path", "value": str(self.catalog_path)},
        )

    def _restore_env(self) -> None:
        if self._env_backup is not None:
            os.environ["RYZHUK_OS_FAILURE_CATALOG_PATH"] = self._env_backup
        else:
            os.environ.pop("RYZHUK_OS_FAILURE_CATALOG_PATH", None)


class TestFailureCatalogNotGuessed(ServerCase):
    def setUp(self) -> None:
        self._env_backup = os.environ.pop("RYZHUK_OS_FAILURE_CATALOG_PATH", None)
        self.addCleanup(self._restore_env)
        self.server_module._ensure_admin()
        self.call("POST", "/api/settings", {"key": "failure_catalog_path", "value": ""})

    def _restore_env(self) -> None:
        if self._env_backup is not None:
            os.environ["RYZHUK_OS_FAILURE_CATALOG_PATH"] = self._env_backup
        else:
            os.environ.pop("RYZHUK_OS_FAILURE_CATALOG_PATH", None)

    def test_get_failures_refuses_explicitly_without_a_configured_catalog(self):
        status, body = self.call("GET", "/api/failures")
        self.assertEqual(status, 400)
        self.assertIn("catalogo Failure Memory non configurato", body["error"])

    def test_uses_the_environment_variable_as_a_fallback(self):
        path = Path(tempfile.mkdtemp()) / "CATALOG.md"
        path.write_text(CATALOG_TEXT, encoding="utf-8")
        os.environ["RYZHUK_OS_FAILURE_CATALOG_PATH"] = str(path)
        status, body = self.call("GET", "/api/failures")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["entries"]), 1)


class TestFailuresCrudCycle(FailureMemoryRouteCase):
    def test_list_get_patch_and_occurrence_round_trip(self):
        status, body = self.call("GET", "/api/failures")
        self.assertEqual(status, 200)
        self.assertEqual(body["entries"][0]["id"], "ERR-001")

        status, entry = self.call(
            "POST",
            "/api/failures",
            {
                "symptoms": "timeout nel worker QLoRA",
                "rootCause": "lease non rilasciata",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(entry["id"], "ERR-002")
        self.assertEqual(entry["status"], "open")

        status, item = self.call("GET", f"/api/failures/{entry['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(item["symptoms"], "timeout nel worker QLoRA")

        status, patched = self.call(
            "PATCH",
            f"/api/failures/{entry['id']}",
            {
                "status": "solved",
                "solution": "rilascio esplicito della lease nel finally",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(patched["status"], "solved")
        self.assertEqual(
            patched["solution"], "rilascio esplicito della lease nel finally"
        )

        status, occurred = self.call(
            "POST", f"/api/failures/{entry['id']}/occurrence", {}
        )
        self.assertEqual(status, 200)
        self.assertEqual(occurred["status"], "recurring")  # era solved, si ripresenta
        self.assertEqual(occurred["occurrences"], 2)

    def test_patch_on_unknown_field_is_rejected(self):
        status, body = self.call(
            "PATCH", "/api/failures/ERR-001", {"symptoms": "cambiato"}
        )
        self.assertEqual(status, 400)

    def test_search_by_status_and_query(self):
        self.call("POST", "/api/failures", {"symptoms": "leak di memoria nel gateway"})
        status, body = self.call("GET", "/api/failures?status=open")
        self.assertEqual(status, 200)
        self.assertEqual([e["id"] for e in body["entries"]], ["ERR-002"])
        status, body = self.call("GET", "/api/failures?q=gateway")
        self.assertEqual(status, 200)
        ids = {e["id"] for e in body["entries"]}
        self.assertEqual(ids, {"ERR-001", "ERR-002"})


class TestFailuresWritePermission(FailureMemoryRouteCase):
    """Requisito 3: "solo proprietario o agente con capacita' adeguata"."""

    def test_a_staff_member_without_an_agent_id_is_denied(self):
        self.call(
            "POST",
            "/api/users",
            {"username": "staff_t018c2", "password": "pw", "role": "operator"},
        )
        _, login = self.call(
            "POST",
            "/api/login",
            {"username": "staff_t018c2", "password": "pw"},
            token=False,
        )
        session = login["token"]
        status, body = self.call(
            "POST", "/api/failures", {"symptoms": "prova negata"}, token=session
        )
        self.assertEqual(status, 403)
        self.assertIn("memoria_scrittura", body["error"])

    def test_a_staff_member_with_a_capable_agent_id_is_allowed(self):
        self.call(
            "POST",
            "/api/users",
            {"username": "staff_t018c2b", "password": "pw", "role": "operator"},
        )
        _, login = self.call(
            "POST",
            "/api/login",
            {"username": "staff_t018c2b", "password": "pw"},
            token=False,
        )
        session = login["token"]
        agent = self.server_module.STORE.add_agent(
            name="Osservatore", provider="anthropic"
        )
        status, body = self.call(
            "POST",
            "/api/failures",
            {"symptoms": "prova consentita", "agentId": agent["id"]},
            token=session,
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["symptoms"], "prova consentita")

    def test_the_owner_never_needs_an_agent_id(self):
        status, body = self.call(
            "POST", "/api/failures", {"symptoms": "prova proprietario"}
        )
        self.assertEqual(status, 200)


class TestFailureMemoryFeedsCodeMemorySearch(FailureMemoryRouteCase):
    """Requisito 2: la stessa ricerca di Code Memory (`find_error_fix`)
    trova una voce appena aggiunta al catalogo, entro un ciclo di reindex."""

    def test_find_error_fix_returns_the_new_failure_entry(self):
        status, entry = self.call(
            "POST",
            "/api/failures",
            {
                "symptoms": "ERR-SEGNALE-UNICO nel router locale",
                "solution": "riavviare il router",
            },
        )
        self.assertEqual(status, 200)
        status, body = self.call(
            "GET", "/api/code-memory/error-fixes?error_signature=ERR-SEGNALE-UNICO"
        )
        self.assertEqual(status, 200)
        ids = {c["pieceId"] for c in body["candidates"]}
        self.assertIn(entry["id"], ids)


class TestLookupBeforeFix(FailureMemoryRouteCase):
    """Requisito 4: la ricerca che una proposta di correzione deve fare
    prima di proporsi."""

    def test_lookup_before_fix_returns_catalog_and_code_memory_matches(self):
        status, body = self.call(
            "POST",
            "/api/failures/lookup-before-fix",
            {"symptomText": "503 dal gateway AI", "files": []},
        )
        self.assertEqual(status, 200)
        self.assertTrue(body["searchedBeforeFix"])
        self.assertTrue(any(m["id"] == "ERR-001" for m in body["catalogMatches"]))

    def test_selfedit_propose_attaches_failure_memory_references(self):
        """Punto di aggancio scelto (requisito 4): `SelfEdit.propose`, dove
        nasce ogni proposta di correzione in Ryzhuk OS."""
        project_root = Path(tempfile.mkdtemp())
        (project_root / "modulo.py").write_text("valore = 1\n", encoding="utf-8")
        editor = self.server_module.selfedit.Editor(
            self.server_module.STORE, root=project_root
        )
        proposal = editor.propose(
            {"id": "agente-test", "name": "Agente"},
            "modulo.py",
            "valore = 1",
            "valore = 2",
            why="503 dal gateway AI",
        )
        self.assertIn("failureMemory", proposal)
        self.assertTrue(proposal["failureMemory"]["searchedBeforeFix"])
        self.assertTrue(
            any(
                m["id"] == "ERR-001"
                for m in proposal["failureMemory"]["catalogMatches"]
            )
        )

    def test_selfedit_propose_survives_a_broken_failure_lookup(self):
        """Un errore nella ricerca del catalogo non blocca mai la proposta."""
        project_root = Path(tempfile.mkdtemp())
        (project_root / "modulo.py").write_text("valore = 1\n", encoding="utf-8")
        editor = self.server_module.selfedit.Editor(
            self.server_module.STORE, root=project_root
        )
        with mock.patch.object(
            self.server_module.selfedit.failure_memory,
            "lookup_before_fix",
            side_effect=ValueError("catalogo illeggibile"),
        ):
            proposal = editor.propose(
                {"id": "agente-test", "name": "Agente"},
                "modulo.py",
                "valore = 1",
                "valore = 2",
                why="503 dal gateway AI",
            )
        self.assertFalse(proposal["failureMemory"]["searchedBeforeFix"])
        self.assertIn("catalogo illeggibile", proposal["failureMemory"]["error"])


if __name__ == "__main__":
    unittest.main()
