"""T-018a1: `/api/context/build`, `/api/context/preview`, `/api/context/runs/{id}`
(RFC-009 §3.3) — sul server vero, con lo store temporaneo di `ServerCase`.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

from ryzhuk_os import context_builder  # noqa: E402


class TestContextBuildRoutes(ServerCase):
    def setUp(self):
        # Ogni prova sul suo file sqlite: nessuna interferenza fra prove/run.
        self._tmp_db = Path(self.token_dir) / f"context_{self._testMethodName}.sqlite3"
        self._orig_db_path = context_builder.DB_PATH
        context_builder.DB_PATH = self._tmp_db
        self.addCleanup(self._restore_db_path)

    def _restore_db_path(self):
        context_builder.DB_PATH = self._orig_db_path

    def test_build_produces_all_fields_and_saves_a_run(self):
        status, body = self.call(
            "POST",
            "/api/context/build",
            {"query": "come funziona il routing dei modelli?"},
        )
        self.assertEqual(status, 200)
        run = body["run"]
        self.assertIn("id", run)
        for field in (
            "system_context",
            "task_context",
            "relevant_files",
            "tool_set",
            "token_budget",
        ):
            self.assertIn(field, run)

    def test_preview_does_not_create_a_run(self):
        status, body = self.call(
            "POST", "/api/context/preview", {"query": "domanda di prova"}
        )
        self.assertEqual(status, 200)
        self.assertNotIn("id", body["run"])

    def test_get_saved_run_returns_it(self):
        _, built = self.call("POST", "/api/context/build", {"query": "domanda salvata"})
        run_id = built["run"]["id"]
        status, body = self.call("GET", f"/api/context/runs/{run_id}")
        self.assertEqual(status, 200)
        self.assertEqual(body["run"]["id"], run_id)

    def test_unknown_run_id_is_404(self):
        status, body = self.call("GET", "/api/context/runs/deadbeef0000")
        self.assertEqual(status, 404)
        self.assertIn("error", body)

    def test_missing_query_is_a_client_error(self):
        status, body = self.call("POST", "/api/context/build", {})
        self.assertEqual(status, 400)
        self.assertIn("error", body)

    def test_two_builds_with_the_same_query_have_the_same_relevant_data(self):
        _, first = self.call("POST", "/api/context/build", {"query": "stessa domanda"})
        _, second = self.call("POST", "/api/context/build", {"query": "stessa domanda"})
        self.assertEqual(
            first["run"]["relevant_files"], second["run"]["relevant_files"]
        )
        self.assertEqual(
            first["run"]["relevant_memories"], second["run"]["relevant_memories"]
        )


if __name__ == "__main__":
    unittest.main()
