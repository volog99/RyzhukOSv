"""PG2: rotte dell'archivio dei progetti e chiave `projects` di `snapshot()`.

Permessi (stessa linea della PR #88): elenco, aggiunta di una cartella, «Riprendi» e
«Archivia» sono solo dell'amministratore, perche' leggono o scelgono percorsi del PC e
«Riprendi» cambia la cartella che la chat legge. `/api/state` mostra `projects` solo
all'amministratore; il flusso `/events` accetta solo il token del proprietario.
"""

from __future__ import annotations

import json
import sys
import tempfile
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

from test_ryzhuk_os import ServerCase  # noqa: E402


class TestProjectArchiveRoutes(ServerCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp()) / "negozio"
        self.folder.mkdir()
        self.server_module.STORE.set_setting("cartella_progetto", "")

    def tearDown(self):
        self.server_module.STORE.set_setting("cartella_progetto", "")

    def _operator(self) -> str:
        self.server_module._ensure_admin()
        self.call(
            "POST",
            "/api/users",
            {"username": "staff_progetti", "password": "pw", "role": "operator"},
        )
        _, login = self.call(
            "POST", "/api/login", {"username": "staff_progetti", "password": "pw"}, token=False
        )
        return login["token"]

    def _add(self) -> dict:
        status, body = self.call("POST", "/api/projects/local", {"root": str(self.folder)})
        self.assertEqual(status, 201, body)
        return body["project"]

    def test_add_list_resume_archive(self):
        card = self._add()
        self.assertEqual(card["root"], str(self.folder.resolve()))
        self.assertEqual(self._add()["projectId"], card["projectId"])

        status, body = self.call("GET", "/api/projects")
        self.assertEqual(status, 200)
        self.assertIn(card["projectId"], [p["projectId"] for p in body["projects"]])

        status, body = self.call("POST", f"/api/projects/{card['projectId']}/resume", {})
        self.assertEqual(status, 200, body)
        self.assertTrue(body["project"]["lastUsedAt"])
        self.assertIn("chat", body["notice"])
        self.assertEqual(self.server_module.project_root(), self.folder.resolve())

        status, body = self.call("POST", f"/api/projects/{card['projectId']}/archive", {})
        self.assertEqual(status, 200)
        self.assertTrue(body["project"]["archived"])
        _, listed = self.call("GET", "/api/projects")
        self.assertNotIn(card["projectId"], [p["projectId"] for p in listed["projects"]])
        _, every = self.call("GET", "/api/projects?archived=1")
        self.assertIn(card["projectId"], [p["projectId"] for p in every["projects"]])

    def test_operator_is_refused_everywhere(self):
        card = self._add()
        token = self._operator()
        for method, path, payload in (
            ("GET", "/api/projects", None),
            ("POST", "/api/projects/local", {"root": str(self.folder)}),
            ("POST", f"/api/projects/{card['projectId']}/resume", {}),
            ("POST", f"/api/projects/{card['projectId']}/archive", {}),
            ("GET", "/api/project-intelligence/state", None),
            ("POST", "/api/project-intelligence/scan", {"projectId": card["projectId"]}),
            ("POST", "/api/project-intelligence/context", {"projectId": card["projectId"]}),
        ):
            status, body = self.call(method, path, payload, token=token)
            self.assertEqual(status, 403, path)
            self.assertNotIn(str(self.folder), json.dumps(body), path)
        self.assertEqual(self.server_module.STORE.setting("cartella_progetto") or "", "")
        self.assertFalse(self.server_module.STORE.project_archive.get(card["projectId"]).archived)

    def test_refuses_data_folder_missing_folder_and_bad_body(self):
        data_dir = self.server_module.TOKEN_FILE.parent
        status, _ = self.call("POST", "/api/projects/local", {"root": str(data_dir)})
        self.assertEqual(status, 403)
        status, _ = self.call("POST", "/api/projects/local", {"root": str(self.folder / "no")})
        self.assertEqual(status, 400)
        status, _ = self.call("POST", "/api/projects/local", {"root": ["x"]})
        self.assertEqual(status, 400)
        status, _ = self.call("POST", "/api/projects/sconosciuto/resume", {})
        self.assertEqual(status, 404)

    def test_resume_missing_folder_keeps_current_folder(self):
        card = self._add()
        self.folder.rmdir()
        status, body = self.call("POST", f"/api/projects/{card['projectId']}/resume", {})
        self.assertEqual(status, 409, body)
        self.assertEqual(self.server_module.STORE.setting("cartella_progetto") or "", "")
        _, listed = self.call("GET", "/api/projects")
        row = [p for p in listed["projects"] if p["projectId"] == card["projectId"]][0]
        self.assertTrue(row["missing"])

    def test_scan_of_missing_folder_is_409_in_italian(self):
        card = self._add()
        self.folder.rmdir()
        status, body = self.call(
            "POST", "/api/project-intelligence/scan", {"projectId": card["projectId"]}
        )
        self.assertEqual(status, 409, body)
        self.assertIn("cartella mancante", body["error"])

    def test_resume_of_folder_containing_data_is_allowed(self):
        # Revisione di PR #99: e' gia' la cartella predefinita (project_root); la scansione
        # non entra comunque in data/.
        data_dir = self.server_module.TOKEN_FILE.parent
        status, body = self.call("POST", "/api/projects/local", {"root": str(data_dir.parent)})
        self.assertEqual(status, 201, body)
        pid = body["project"]["projectId"]
        try:
            status, body = self.call("POST", f"/api/projects/{pid}/resume", {})
            self.assertEqual(status, 200, body)
            self.assertEqual(
                self.server_module.STORE.setting("cartella_progetto"), str(data_dir.parent)
            )
        finally:
            self.call("POST", f"/api/projects/{pid}/archive", {})

    def test_state_has_missions_and_projects_only_for_admin(self):
        card = self._add()
        _, state = self.call("GET", "/api/state")
        self.assertIn("missions", state)
        self.assertIn(card["projectId"], [p["projectId"] for p in state["projects"]])
        _, seen = self.call("GET", "/api/state", token=self._operator())
        self.assertIn("missions", seen)
        self.assertEqual(seen["projects"], [])

    def test_owner_event_stream_snapshot_has_projects(self):
        card = self._add()
        url = f"http://127.0.0.1:{self.port}/events?token={self.server_module.TOKEN}"
        with urllib.request.urlopen(url, timeout=10) as stream:
            for raw in stream:
                line = raw.decode("utf-8").strip()
                if line.startswith("data:"):
                    first = json.loads(line[5:])
                    break
        self.assertEqual(first["kind"], "snapshot")
        self.assertIn("missions", first)
        self.assertIn(card["projectId"], [p["projectId"] for p in first["projects"]])

    def test_announce_projects_does_not_touch_missions(self):
        self._add()
        with mock.patch.object(self.server_module, "publish") as sent:
            self.server_module._announce_projects()
        message = sent.call_args[0][0]
        self.assertEqual(message["kind"], "projects")
        self.assertNotIn("missions", message)
        self.assertTrue(message["projects"])

    def test_work_order_root_points_to_the_same_project_id(self):
        card = self._add()
        pid = card["projectId"]
        status, _ = self.call(
            "POST", "/api/projects", {"projectId": pid, "objective": "sconto sul carrello"}
        )
        self.assertEqual(status, 201)
        status, body = self.call("POST", f"/api/projects/{pid}/resume", {})
        self.assertEqual(status, 200)
        self.assertEqual(body["workOrder"]["projectId"], pid)
