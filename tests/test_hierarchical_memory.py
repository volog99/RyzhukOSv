from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import threading
import time
import unittest

from ryzhuk_os.hierarchical_memory import (
    AccessDenied,
    Conflict,
    HierarchicalMemory,
    Locked,
    can_read,
    can_write,
)

OWNER = {"id": "u1", "role": "admin"}
STAFF = {"id": "u2", "role": "operator"}
AGENT = {"id": "agent-7", "role": "agent"}


def _memory() -> tuple[sqlite3.Connection, HierarchicalMemory]:
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    return db, HierarchicalMemory(db, threading.RLock())


class TestAcl(unittest.TestCase):
    def test_the_owner_reads_and_writes_everything(self):
        self.assertTrue(can_read(OWNER, "system", "x"))
        self.assertTrue(can_write(OWNER, "system", "x"))

    def test_an_agent_reads_and_writes_its_own_scope(self):
        self.assertTrue(can_read(AGENT, "agent", "agent-7"))
        self.assertTrue(can_write(AGENT, "agent", "agent-7"))
        self.assertFalse(can_read(AGENT, "agent", "agent-8"))

    def test_personal_is_private(self):
        self.assertTrue(can_read({"id": "u2"}, "personal", "u2"))
        self.assertFalse(can_read({"id": "u2"}, "personal", "u3"))

    def test_system_is_owner_only(self):
        self.assertFalse(can_read(STAFF, "system", "x"))
        self.assertFalse(can_write(STAFF, "system", "x"))

    def test_a_staff_member_reads_project_but_cannot_write(self):
        self.assertTrue(can_read(STAFF, "project", "proj-1"))
        self.assertFalse(can_write(STAFF, "project", "proj-1"))


class TestHierarchicalMemory(unittest.TestCase):
    def setUp(self):
        self.db, self.memory = _memory()

    def tearDown(self):
        self.db.close()

    def test_an_agent_writes_and_recalls_its_own_memory(self):
        self.memory.remember("agent", "agent-7", "il rilascio è venerdì", AGENT)
        found = self.memory.recall(AGENT, "agent", "agent-7")
        self.assertEqual([r["text"] for r in found], ["il rilascio è venerdì"])

    def test_provenance_records_the_actor(self):
        entry = self.memory.remember("agent", "agent-7", "nota", AGENT)
        self.assertEqual(entry["actor"], "agent-7")

    def test_a_staff_member_cannot_write_to_an_office(self):
        with self.assertRaises(AccessDenied):
            self.memory.remember("office", "web", "regola", STAFF)

    def test_the_owner_can_write_to_any_level(self):
        entry = self.memory.remember("office", "web", "regola del proprietario", OWNER)
        self.assertEqual(entry["level"], "office")

    def test_an_unknown_level_is_refused(self):
        with self.assertRaises(KeyError):
            self.memory.remember("sconosciuto", "x", "testo", OWNER)

    def test_update_bumps_the_revision(self):
        entry = self.memory.remember("agent", "agent-7", "prima", AGENT)
        updated = self.memory.update(entry["id"], "dopo", AGENT, base_revision=0)
        self.assertEqual(updated["revision"], 1)
        self.assertEqual(updated["text"], "dopo")

    def test_a_stale_update_is_a_conflict(self):
        entry = self.memory.remember("agent", "agent-7", "prima", AGENT)
        self.memory.update(entry["id"], "dopo", AGENT, base_revision=0)
        with self.assertRaises(Conflict):
            self.memory.update(entry["id"], "troppo tardi", AGENT, base_revision=0)

    def test_an_update_without_write_access_is_denied(self):
        entry = self.memory.remember("office", "web", "regola", OWNER)
        with self.assertRaises(AccessDenied):
            self.memory.update(entry["id"], "modificata", STAFF, base_revision=0)

    def test_temporary_memory_expires_and_is_purged(self):
        self.memory.remember("temporary", "u2", "appunto volatile", STAFF, ttl=0.0)
        self.assertEqual(self.memory.purge_expired(), 1)
        self.assertEqual(self.memory.recall(STAFF, "temporary", "u2"), [])

    def test_permanent_memory_never_expires(self):
        entry = self.memory.remember("agent", "agent-7", "permanente", AGENT)
        self.assertIsNone(entry["expiresAt"])
        self.assertEqual(self.memory.purge_expired(), 0)

    def test_recall_is_scoped_to_level_and_scope(self):
        self.memory.remember("agent", "agent-7", "solo per sette", AGENT)
        self.memory.remember(
            "agent", "agent-8", "solo per otto", {"id": "agent-8", "role": "agent"}
        )
        found = self.memory.recall(AGENT, "agent", "agent-7")
        self.assertEqual([r["text"] for r in found], ["solo per sette"])


class TestMigration(unittest.TestCase):
    """RFC-009 SS3.1: un database con righe scritte prima dei campi additivi
    resta leggibile, ogni riga vecchia riceve i default della colonna."""

    def test_a_row_written_with_the_old_schema_gets_the_new_defaults(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        lock = threading.RLock()
        # Schema "vecchio": nessuna delle colonne additive esiste ancora.
        db.execute(
            "CREATE TABLE shared_memory (id TEXT PRIMARY KEY, level TEXT NOT NULL,"
            " scope_id TEXT NOT NULL, text TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'note',"
            " actor TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 0,"
            " created_at REAL NOT NULL, expires_at REAL)"
        )
        db.execute(
            "INSERT INTO shared_memory (id, level, scope_id, text, actor, created_at)"
            " VALUES ('old1', 'agent', 'agent-7', 'ricordo di prima', 'agent-7', 0.0)"
        )
        db.commit()

        memory = HierarchicalMemory(db, lock)
        found = memory.recall(AGENT, "agent", "agent-7")
        self.assertEqual(len(found), 1)
        row = found[0]
        self.assertEqual(row["text"], "ricordo di prima")
        self.assertEqual(row["status"], "active")
        self.assertEqual(row["title"], "")
        self.assertEqual(row["sensitivity"], "internal")
        self.assertIsNone(row["importance"])
        self.assertIsNone(row["confidence"])
        self.assertEqual(row["links"], [])
        db.close()


class TestSearch(unittest.TestCase):
    def setUp(self):
        self.db, self.memory = _memory()

    def tearDown(self):
        self.db.close()

    def test_finds_by_text_and_excludes_archived_by_default(self):
        entry = self.memory.remember(
            "agent", "agent-7", "il rilascio slitta a marzo", AGENT
        )
        self.memory.remember("agent", "agent-7", "tutt'altro argomento", AGENT)
        self.memory.archive("agent", "agent-7", entry["id"], AGENT)
        other = self.memory.remember(
            "agent", "agent-7", "un altro rilascio previsto", AGENT
        )

        found = self.memory.search(AGENT, "rilascio")
        self.assertEqual([r["id"] for r in found], [other["id"]])

    def test_finds_words_with_accents(self):
        """Le parole italiane accentate non si spezzano nella ricerca FTS5."""
        entry = self.memory.remember(
            "agent", "agent-7", "perché la città è ferma", AGENT
        )
        ids = [hit["id"] for hit in self.memory.search(AGENT, "perché città")]
        self.assertIn(entry["id"], ids)

    def test_status_filter_can_ask_for_archived_explicitly(self):
        entry = self.memory.remember("agent", "agent-7", "il rilascio slitta", AGENT)
        self.memory.archive("agent", "agent-7", entry["id"], AGENT)
        found = self.memory.search(AGENT, "rilascio", status="archived")
        self.assertEqual([r["id"] for r in found], [entry["id"]])

    def test_level_filter_narrows_the_search(self):
        self.memory.remember("agent", "agent-7", "nota sul rilascio", AGENT)
        self.memory.remember("office", "web", "nota sul rilascio", OWNER)
        found = self.memory.search(OWNER, "rilascio", levels=["office"])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["level"], "office")

    def test_acl_hides_what_the_actor_cannot_read(self):
        self.memory.remember("agent", "agent-7", "segreto di sette", AGENT)
        other_agent = {"id": "agent-8", "role": "agent"}
        found = self.memory.search(other_agent, "segreto", levels=["agent"])
        self.assertEqual(found, [])

    def test_search_is_fast_on_a_thousand_rows(self):
        for i in range(1000):
            self.memory.remember(
                "agent", "agent-7", f"nota numero {i} sul progetto", AGENT
            )
        start = time.monotonic()
        found = self.memory.search(AGENT, "progetto", limit=20)
        elapsed = time.monotonic() - start
        self.assertLessEqual(len(found), 20)
        self.assertLess(elapsed, 1.0)


class TestPatch(unittest.TestCase):
    def setUp(self):
        self.db, self.memory = _memory()

    def tearDown(self):
        self.db.close()

    def test_patch_changes_fields_and_bumps_the_revision(self):
        entry = self.memory.remember("agent", "agent-7", "prima", AGENT)
        updated = self.memory.patch(
            "agent",
            "agent-7",
            entry["id"],
            AGENT,
            0,
            {"title": "titolo", "importance": 0.5, "status": "deprecated"},
        )
        self.assertEqual(updated["revision"], 1)
        self.assertEqual(updated["title"], "titolo")
        self.assertEqual(updated["importance"], 0.5)
        self.assertEqual(updated["status"], "deprecated")

    def test_a_stale_revision_is_a_conflict(self):
        entry = self.memory.remember("agent", "agent-7", "prima", AGENT)
        self.memory.patch("agent", "agent-7", entry["id"], AGENT, 0, {"title": "uno"})
        with self.assertRaises(Conflict):
            self.memory.patch(
                "agent", "agent-7", entry["id"], AGENT, 0, {"title": "due"}
            )

    def test_a_locked_memory_refuses_any_change(self):
        entry = self.memory.remember("agent", "agent-7", "prima", AGENT)
        self.memory.patch(
            "agent", "agent-7", entry["id"], AGENT, 0, {"status": "locked"}
        )
        with self.assertRaises(Locked):
            self.memory.patch(
                "agent",
                "agent-7",
                entry["id"],
                AGENT,
                1,
                {"title": "non dovrebbe passare"},
            )

    def test_only_the_owner_can_unlock_a_locked_memory(self):
        entry = self.memory.remember("agent", "agent-7", "prima", AGENT)
        self.memory.patch(
            "agent", "agent-7", entry["id"], AGENT, 0, {"status": "locked"}
        )
        with self.assertRaises(Locked):
            self.memory.patch(
                "agent", "agent-7", entry["id"], AGENT, 1, {"status": "active"}
            )
        unlocked = self.memory.patch(
            "agent", "agent-7", entry["id"], OWNER, 1, {"status": "active"}
        )
        self.assertEqual(unlocked["status"], "active")

    def test_an_out_of_range_importance_is_refused(self):
        entry = self.memory.remember("agent", "agent-7", "prima", AGENT)
        with self.assertRaises(ValueError):
            self.memory.patch(
                "agent", "agent-7", entry["id"], AGENT, 0, {"importance": 3}
            )

    def test_patch_stores_the_audit_ref(self):
        entry = self.memory.remember("agent", "agent-7", "prima", AGENT)
        updated = self.memory.patch(
            "agent",
            "agent-7",
            entry["id"],
            AGENT,
            0,
            {"title": "t"},
            audit_ref="ref-123",
        )
        self.assertEqual(updated["auditRef"], "ref-123")


class TestArchive(unittest.TestCase):
    def setUp(self):
        self.db, self.memory = _memory()

    def tearDown(self):
        self.db.close()

    def test_archive_sets_status_and_the_row_still_exists(self):
        entry = self.memory.remember("agent", "agent-7", "da archiviare", AGENT)
        archived = self.memory.archive(
            "agent", "agent-7", entry["id"], AGENT, audit_ref="r1"
        )
        self.assertEqual(archived["status"], "archived")
        self.assertEqual(archived["auditRef"], "r1")
        row = self.memory._row(
            "SELECT * FROM shared_memory WHERE id = ?", (entry["id"],)
        )
        self.assertIsNotNone(row)
        self.assertEqual(row["status"], "archived")

    def test_archived_memories_do_not_appear_in_the_default_search(self):
        entry = self.memory.remember("agent", "agent-7", "da archiviare presto", AGENT)
        self.memory.archive("agent", "agent-7", entry["id"], AGENT)
        found = self.memory.search(AGENT, "archiviare")
        self.assertEqual(found, [])

    def test_a_locked_memory_cannot_be_archived(self):
        entry = self.memory.remember("agent", "agent-7", "prima", AGENT)
        self.memory.patch(
            "agent", "agent-7", entry["id"], AGENT, 0, {"status": "locked"}
        )
        with self.assertRaises(Locked):
            self.memory.archive("agent", "agent-7", entry["id"], AGENT)


class TestRecallUpdatesLastUsed(unittest.TestCase):
    def setUp(self):
        self.db, self.memory = _memory()

    def tearDown(self):
        self.db.close()

    def test_recall_stamps_last_used_at(self):
        entry = self.memory.remember("agent", "agent-7", "nota", AGENT)
        self.assertIsNone(entry["lastUsedAt"])
        found = self.memory.recall(AGENT, "agent", "agent-7")
        self.assertIsNotNone(found[0]["lastUsedAt"])


if __name__ == "__main__":
    unittest.main()

class TestScopedMemorySearch(unittest.TestCase):
    def test_scope_and_permissions_in_both_search_modes(self):
        db, mem = _memory()
        self.addCleanup(db.close)
        project = mem.remember("project", "scope-a", "verifica quaderno", OWNER)
        mem.remember("project", "scope-b", "verifica quaderno", OWNER)
        mem.remember("personal", "scope-a", "verifica quaderno", OWNER)
        for indexed in (mem._has_fts, False):
            with self.subTest(indexed=indexed):
                mem._has_fts = indexed
                hits = mem.search(STAFF, "quaderno", scope_id="scope-a")
                self.assertEqual([x["id"] for x in hits], [project["id"]])
                self.assertEqual(mem.search(STAFF, "quaderno", scope_id="scope"), [])


class TestConcurrentMemoryUpdates(unittest.TestCase):
    def test_two_writers_from_same_revision_have_one_winner_after_reopen(self):
        start = threading.Barrier(2)

        class RacingMemory(HierarchicalMemory):
            def _write_revision(self, *args, **kwargs):
                start.wait(timeout=3)
                return super()._write_revision(*args, **kwargs)

        with TemporaryDirectory() as work:
            database = Path(work) / "memory.db"

            def connect(cls=HierarchicalMemory):
                db = sqlite3.connect(database)
                db.row_factory = sqlite3.Row
                return db, cls(db, threading.Lock())

            db, memory = connect()
            saved = memory.remember("project", "x", "original", OWNER, source_ref="review-42")
            other = memory.remember("project", "y", "unrelated", OWNER)
            db.close()

            def save(text):
                db, memory = connect(RacingMemory)
                try:
                    return "saved", memory.patch("project", "x", saved["id"], OWNER, 0, {"text": text})
                except Conflict as error:
                    return "conflict", error.current
                finally:
                    db.close()

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = dict(pool.map(save, ("alphadraft", "bravodraft")))
            self.assertEqual(set(results), {"saved", "conflict"})
            self.assertEqual(results["saved"], results["conflict"])
            first = results["saved"]
            self.assertEqual(first["revision"], 1)
            db, memory = connect()
            try:
                self.assertEqual(memory.recall(OWNER, "project", "x")[0]["text"], first["text"])
                self.assertEqual(memory.recall(OWNER, "project", "y")[0]["id"], other["id"])
                result = memory.search(OWNER, first["text"])
                self.assertEqual([x["sourceRef"] for x in result], ["review-42"])
                lost = "bravodraft" if first["text"] == "alphadraft" else "alphadraft"
                self.assertEqual(memory.search(OWNER, lost), [])
            finally:
                db.close()
