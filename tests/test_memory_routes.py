"""T-018b1 (RFC-009 SS3.1, Advanced Memory Engine): rotte HTTP nuove sopra
`hierarchical_memory` - `GET /api/memory/search`, `PATCH`/`DELETE
/api/memory/{level}/{scope}/{id}` - e la scrittura dell'`audit_ref` nel
registro firmato per ogni scrittura (remember/patch/delete)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402


def _ledger_has_ref(store, ref: str) -> bool:
    """L'`audit_ref` e' risolvibile: una riga del registro firmato lo porta
    nel `detail`, esattamente come scritto da `_memory_note` in server.py."""
    return any(
        f"[{ref}]" in (row.get("detail") or "") for row in store.ledger.read(500)
    )


class TestMemoryRemember(ServerCase):
    def test_remember_returns_a_resolvable_audit_ref(self):
        self.server_module._ensure_admin()
        status, body = self.call(
            "POST",
            "/api/memory/office/web",
            {"text": "regola nuova", "title": "Titolo"},
        )
        self.assertEqual(status, 200)
        entry = body["memory"]
        self.assertTrue(entry["auditRef"])
        self.assertEqual(entry["title"], "Titolo")
        self.assertEqual(entry["status"], "active")
        self.assertTrue(_ledger_has_ref(self.server_module.STORE, entry["auditRef"]))


class TestMemorySearch(ServerCase):
    def test_search_finds_by_text_and_excludes_archived(self):
        self.server_module._ensure_admin()
        self.call(
            "POST", "/api/memory/office/web", {"text": "il rilascio slitta a marzo"}
        )
        _status, remembered = self.call(
            "POST", "/api/memory/office/web", {"text": "il rilascio di aprile"}
        )
        memory_id = remembered["memory"]["id"]
        self.call("DELETE", f"/api/memory/office/web/{memory_id}")

        status, body = self.call("GET", "/api/memory/search?q=rilascio")
        self.assertEqual(status, 200)
        texts = [
            r["text"] for r in body["results"] if r["source"] == "hierarchical_memory"
        ]
        self.assertIn("il rilascio slitta a marzo", texts)
        self.assertNotIn("il rilascio di aprile", texts)

    def test_search_filters_by_level(self):
        self.server_module._ensure_admin()
        self.call("POST", "/api/memory/office/web", {"text": "nota livello ufficio"})
        self.call("POST", "/api/memory/project/sito", {"text": "nota livello progetto"})
        status, body = self.call("GET", "/api/memory/search?q=nota&levels=project")
        self.assertEqual(status, 200)
        levels = {
            r["level"] for r in body["results"] if r["source"] == "hierarchical_memory"
        }
        self.assertEqual(levels, {"project"})


    def test_search_does_not_mix_distinct_projects_with_the_same_keywords(self):
        self.server_module._ensure_admin()
        expected = self.call(
            "POST", "/api/memory/project/cabina",
            {"text": "Collaudo memoria filtro"},
        )[1]["memory"]
        self.call("POST", "/api/memory/project/cabina2", {"text": "Collaudo memoria filtro"})
        self.call("POST", "/api/memory/office/cabina", {"text": "Collaudo memoria filtro"})
        url = "/api/memory/search?scopeId=cabina&levels=project"
        for query in ("", "&q=collaudo+memoria+filtro"):
            status, body = self.call("GET", url + query)
            self.assertEqual(status, 200)
            self.assertEqual([x["id"] for x in body["results"]], [expected["id"]])
        status, body = self.call("GET", "/api/memory/search?q=collaudo&scopeId=cabin")
        self.assertEqual(status, 200)
        self.assertEqual(body["results"], [])

    def test_project_search_returns_origin_references(self):
        self.server_module._ensure_admin()
        status, created = self.call(
            "POST", "/api/memory/project/sito",
            {"text": "Decisione deploy", "sourceKind": "review",
             "sourceRef": "review-42", "links": ["task-90"]},
        )
        self.assertEqual(status, 200)
        found = self.call("GET", "/api/memory/search?q=deploy&levels=project")[1]["results"]
        entry = next(r for r in found if r["id"] == created["memory"]["id"])
        for attr in ("actor", "sourceKind", "sourceRef", "auditRef", "createdAt", "links"):
            self.assertEqual(entry[attr], created["memory"][attr], attr)


class TestMemoryPatch(ServerCase):
    def test_patch_updates_fields_and_bumps_revision(self):
        self.server_module._ensure_admin()
        _status, created = self.call(
            "POST", "/api/memory/office/web", {"text": "prima"}
        )
        memory_id = created["memory"]["id"]
        status, body = self.call(
            "PATCH",
            f"/api/memory/office/web/{memory_id}",
            {"revision": 0, "title": "aggiornato", "importance": 0.7},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["memory"]["revision"], 1)
        self.assertEqual(body["memory"]["title"], "aggiornato")
        self.assertEqual(body["memory"]["importance"], 0.7)
        self.assertTrue(
            _ledger_has_ref(self.server_module.STORE, body["memory"]["auditRef"])
        )

    def test_a_stale_revision_is_refused_with_409(self):
        self.server_module._ensure_admin()
        _status, created = self.call(
            "POST", "/api/memory/office/web", {"text": "prima"}
        )
        memory_id = created["memory"]["id"]
        self.call(
            "PATCH",
            f"/api/memory/office/web/{memory_id}",
            {"revision": 0, "title": "uno"},
        )
        status, body = self.call(
            "PATCH",
            f"/api/memory/office/web/{memory_id}",
            {"revision": 0, "title": "due"},
        )
        self.assertEqual(status, 409)
        self.assertEqual(body["current"]["title"], "uno")
        self.assertEqual(body["current"]["revision"], 1)

    def test_a_locked_memory_refuses_patch_with_423(self):
        self.server_module._ensure_admin()
        _status, created = self.call(
            "POST", "/api/memory/office/web", {"text": "prima"}
        )
        memory_id = created["memory"]["id"]
        self.call(
            "PATCH",
            f"/api/memory/office/web/{memory_id}",
            {"revision": 0, "status": "locked"},
        )
        status, body = self.call(
            "PATCH",
            f"/api/memory/office/web/{memory_id}",
            {"revision": 1, "title": "no"},
        )
        self.assertEqual(status, 423)


class TestMemoryDelete(ServerCase):
    def test_delete_archives_instead_of_removing(self):
        self.server_module._ensure_admin()
        _status, created = self.call(
            "POST", "/api/memory/office/web", {"text": "da archiviare"}
        )
        memory_id = created["memory"]["id"]
        status, body = self.call("DELETE", f"/api/memory/office/web/{memory_id}")
        self.assertEqual(status, 200)
        self.assertEqual(body["memory"]["status"], "archived")
        self.assertTrue(
            _ledger_has_ref(self.server_module.STORE, body["memory"]["auditRef"])
        )

        recalled = self.call("GET", "/api/memory/office/web")[1]["memories"]
        self.assertTrue(any(m["id"] == memory_id for m in recalled))

        searched = self.call("GET", "/api/memory/search?q=archiviare")[1]["results"]
        self.assertFalse(any(r.get("id") == memory_id for r in searched))

    def test_archive_from_an_old_panel_does_not_hide_newer_content(self):
        self.server_module._ensure_admin()
        created = self.call(
            "POST", "/api/memory/project/sito", {"text": "Prima versione"}
        )[1]["memory"]
        path = f"/api/memory/project/sito/{created['id']}"
        status, _ = self.call("PATCH", path, {"revision": 0, "text": "Versione nuova"})
        self.assertEqual(status, 200)
        status, payload = self.call("DELETE", path + "?revision=0")
        self.assertEqual(status, 409)
        self.assertEqual(payload["current"]["text"], "Versione nuova")
        self.assertEqual(payload["current"]["status"], "active")
        status, payload = self.call("DELETE", path + "?revision=1")
        self.assertEqual(status, 200)
        self.assertEqual(payload["memory"]["status"], "archived")

    def test_a_locked_memory_cannot_be_deleted(self):
        self.server_module._ensure_admin()
        _status, created = self.call(
            "POST", "/api/memory/office/web", {"text": "bloccato"}
        )
        memory_id = created["memory"]["id"]
        self.call(
            "PATCH",
            f"/api/memory/office/web/{memory_id}",
            {"revision": 0, "status": "locked"},
        )
        status, _body = self.call("DELETE", f"/api/memory/office/web/{memory_id}")
        self.assertEqual(status, 423)


if __name__ == "__main__":
    unittest.main()
