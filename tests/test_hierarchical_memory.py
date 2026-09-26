import sqlite3
import threading
import unittest

from ryzhuk_os.hierarchical_memory import (
    AccessDenied,
    Conflict,
    HierarchicalMemory,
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


if __name__ == "__main__":
    unittest.main()
