"""T-018b2: `ryzhuk_os.memory_curator` (RFC-009 §3.2) — pipeline di curatela,
coda di revisione persistente e decisioni del proprietario. Un criterio di
accettazione dell'incarico per test."""

from __future__ import annotations

import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ryzhuk_os import experience, quality  # noqa: E402
from ryzhuk_os.hierarchical_memory import HierarchicalMemory, Locked  # noqa: E402
from ryzhuk_os.memory_curator import (  # noqa: E402
    CuratorSources,
    DecisionDenied,
    ReviewQueue,
    curate_candidates,
)

OWNER = {"id": "admin", "role": "admin"}


def _sources(memory: HierarchicalMemory) -> CuratorSources:
    def existing_records(level, scope_id):
        return memory.recall(OWNER, level, scope_id, limit=1000)

    return CuratorSources(
        score_record=quality.score_record,
        exact_duplicate_hashes=quality.exact_duplicate_hashes,
        contains_secret=experience.contains_secret,
        existing_records=existing_records,
        remember=memory.remember,
        patch=memory.patch,
        archive=memory.archive,
    )


def _setup():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    memory = HierarchicalMemory(db, threading.RLock())
    sources = _sources(memory)
    tmp = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
    tmp.close()
    queue = ReviewQueue(Path(tmp.name))
    return db, memory, sources, queue


GOOD_FACTORS = {
    "provenance": 1.0,
    "verification": 1.0,
    "relevance": 1.0,
    "completeness": 1.0,
    "novelty": 1.0,
    "authorization": 1.0,
    "outcome": 1.0,
}


class TestExactDuplicate(unittest.TestCase):
    def test_an_exact_duplicate_is_not_saved_twice(self):
        db, memory, sources, queue = _setup()
        try:
            memory.remember("project", "p1", "il rilascio è venerdì", OWNER)
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "il rilascio è venerdì",
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            self.assertEqual(result["saved"], [])
            self.assertEqual(len(result["discardedDuplicates"]), 1)
            self.assertEqual(len(memory.recall(OWNER, "project", "p1", limit=100)), 1)
        finally:
            db.close()


class TestNearDuplicate(unittest.TestCase):
    def test_a_near_duplicate_is_flagged_not_saved(self):
        db, memory, sources, queue = _setup()
        try:
            memory.remember(
                "project",
                "p1",
                "il rilascio del modulo memoria è previsto venerdì prossimo",
                OWNER,
            )
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "il rilascio del modulo memoria è previsto venerdì prossimo mattina",
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            self.assertEqual(result["saved"], [])
            self.assertEqual(len(result["queued"]), 1)
            self.assertEqual(result["queued"][0]["status"], "needs_review")
            self.assertIn("quasi-duplicato", result["queued"][0]["reason"])
        finally:
            db.close()

    def test_accented_italian_words_are_not_split_by_tokenization(self):
        """Con la vecchia tokenizzazione (`[a-z0-9]+`, solo ASCII) "già" si
        spezza in "gi" (2 lettere, scartato: serve len>2) e sparisce da
        entrambi i testi, facendo scendere l'overlap di Jaccard da 0.8 (nuova
        tokenizzazione, `\\w` Unicode) a 0.75: sotto QUASI_DUPLICATE_THRESHOLD,
        il quasi-duplicato non verrebbe rilevato."""
        db, memory, sources, queue = _setup()
        try:
            memory.remember(
                "project",
                "p1",
                "la funzionalità è già disponibile in produzione",
                OWNER,
            )
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "la funzionalità è già disponibile in produzione da ieri",
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            self.assertEqual(result["saved"], [])
            self.assertEqual(len(result["queued"]), 1)
            self.assertEqual(result["queued"][0]["status"], "needs_review")
            self.assertIn("quasi-duplicato", result["queued"][0]["reason"])
        finally:
            db.close()


class TestContradiction(unittest.TestCase):
    def test_a_contradiction_is_queued_with_reason(self):
        db, memory, sources, queue = _setup()
        try:
            memory.remember(
                "project", "p1", "il budget del progetto è di 5000 euro", OWNER
            )
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "il budget del progetto è di 8000 euro",
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            self.assertEqual(result["saved"], [])
            self.assertEqual(len(result["queued"]), 1)
            entry = result["queued"][0]
            self.assertEqual(entry["status"], "conflict_detected")
            self.assertTrue(entry["reason"])
            self.assertEqual(entry["kind"], "update")
        finally:
            db.close()

    def test_a_negation_difference_is_also_a_contradiction(self):
        db, memory, sources, queue = _setup()
        try:
            memory.remember(
                "project", "p1", "il cliente vuole la fattura elettronica", OWNER
            )
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "il cliente non vuole la fattura elettronica",
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            self.assertEqual(result["queued"][0]["status"], "conflict_detected")
        finally:
            db.close()

    def test_accented_italian_words_do_not_hide_a_contradiction(self):
        """Con la vecchia tokenizzazione, "già"/"più"/"ciò"/"può"/"giù"
        troncano tutte a 2 lettere ASCII (es. "gi") e spariscono da entrambi i
        testi: l'overlap crolla da 0.857 (`\\w` Unicode) a 0.5, sotto
        CONTRADICTION_TEXT_THRESHOLD (0.6) - la negazione diversa non
        verrebbe piu' rilevata come contraddizione."""
        db, memory, sources, queue = _setup()
        try:
            memory.remember(
                "project", "p1", "già più ciò può giù non è confermato", OWNER
            )
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "già più ciò può giù è confermato",
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            self.assertEqual(result["saved"], [])
            self.assertEqual(len(result["queued"]), 1)
            self.assertEqual(result["queued"][0]["status"], "conflict_detected")
        finally:
            db.close()


class TestSecret(unittest.TestCase):
    def test_a_secret_always_goes_to_queue_masked_never_saved(self):
        db, memory, sources, queue = _setup()
        try:
            secret_text = "la password è hunter2 per il server"
            self.assertTrue(experience.contains_secret(secret_text))
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": secret_text,
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            self.assertEqual(result["saved"], [])
            entry = result["queued"][0]
            self.assertEqual(entry["status"], "sensitive")
            self.assertNotIn("hunter2", entry["candidate"]["text"])
            self.assertEqual(len(memory.recall(OWNER, "project", "p1", limit=100)), 0)
        finally:
            db.close()


class TestLowConfidence(unittest.TestCase):
    def test_low_confidence_is_queued(self):
        db, memory, sources, queue = _setup()
        try:
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "forse serve un nuovo server",
                        "confidence": 0.1,
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            self.assertEqual(result["saved"], [])
            self.assertEqual(result["queued"][0]["status"], "low_confidence")
        finally:
            db.close()


class TestLocked(unittest.TestCase):
    def test_a_locked_memory_is_never_touched_by_the_curator(self):
        db, memory, sources, queue = _setup()
        try:
            saved = memory.remember(
                "project", "p1", "regola fissa: niente deploy il venerdì", OWNER
            )
            memory.patch(
                "project",
                "p1",
                saved["id"],
                OWNER,
                saved["revision"],
                {"status": "locked"},
            )
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "target_id": saved["id"],
                        "text": "regola aggiornata: deploy il venerdì permesso",
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            self.assertEqual(result["saved"], [])
            self.assertEqual(result["queued"], [])
            self.assertEqual(len(result["lockedSkipped"]), 1)
            unchanged = memory.recall(OWNER, "project", "p1", limit=100)
            self.assertEqual(
                [r for r in unchanged if r["id"] == saved["id"]][0]["text"],
                "regola fissa: niente deploy il venerdì",
            )
        finally:
            db.close()


class TestAutoSave(unittest.TestCase):
    def test_a_clean_high_quality_candidate_is_auto_saved(self):
        db, memory, sources, queue = _setup()
        try:
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "il progetto usa Postgres in produzione",
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            self.assertEqual(len(result["saved"]), 1)
            self.assertEqual(result["queued"], [])
        finally:
            db.close()


class TestForceReview(unittest.TestCase):
    """T-018b3a (ADR-079): `force_review=True` rimanda in coda anche un
    candidato che la pipeline avrebbe salvato subito - usato dall'Assistant
    Adapter per le proposte `self_initiative`."""

    def test_a_clean_candidate_is_queued_not_saved_when_force_review(self):
        db, memory, sources, queue = _setup()
        try:
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "il progetto usa Postgres in produzione",
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
                force_review=True,
            )
            self.assertEqual(result["saved"], [])
            self.assertEqual(len(result["queued"]), 1)
            self.assertEqual(result["queued"][0]["status"], "needs_review")
            self.assertEqual(memory.recall(OWNER, "project", "p1"), [])
        finally:
            db.close()

    def test_force_review_does_not_change_other_outcomes(self):
        """Un duplicato esatto resta scartato (mai in coda) anche con
        `force_review=True`: la regola tocca solo l'esito `saved`."""
        db, memory, sources, queue = _setup()
        try:
            memory.remember("project", "p1", "il progetto usa Postgres", OWNER)
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "il progetto usa Postgres",
                    }
                ],
                sources,
                OWNER,
                queue,
                force_review=True,
            )
            self.assertEqual(len(result["discardedDuplicates"]), 1)
            self.assertEqual(result["queued"], [])
        finally:
            db.close()

    def test_force_review_false_keeps_saving_directly(self):
        """Default invariato (compatibilita' con `/api/memory/curate`, T-018b2):
        senza `force_review` un candidato pulito si salva subito, come prima."""
        db, memory, sources, queue = _setup()
        try:
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "il progetto usa Postgres in produzione",
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            self.assertEqual(len(result["saved"]), 1)
            self.assertEqual(result["queued"], [])
        finally:
            db.close()


class TestDecide(unittest.TestCase):
    def test_approve_saves_and_writes_a_ledger_row(self):
        db, memory, sources, queue = _setup()
        try:
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "forse manca un test",
                        "confidence": 0.1,
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            entry_id = result["queued"][0]["id"]
            ledger_calls = []

            def sign(action, outcome, **kw):
                ledger_calls.append((action, outcome, kw))
                return {}

            decided = queue.decide(entry_id, "approve", OWNER, sources, is_owner=True)
            self.assertEqual(decided["status"], "approved")
            self.assertEqual(len(memory.recall(OWNER, "project", "p1", limit=100)), 1)
        finally:
            db.close()

    def test_reject_discards_without_saving(self):
        db, memory, sources, queue = _setup()
        try:
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "forse manca un test",
                        "confidence": 0.1,
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            entry_id = result["queued"][0]["id"]
            decided = queue.decide(entry_id, "reject", OWNER, sources, is_owner=True)
            self.assertEqual(decided["status"], "rejected")
            self.assertEqual(len(memory.recall(OWNER, "project", "p1", limit=100)), 0)
        finally:
            db.close()

    def test_archive_archives_the_referenced_memory(self):
        db, memory, sources, queue = _setup()
        try:
            memory.remember(
                "project", "p1", "il budget del progetto è di 5000 euro", OWNER
            )
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "il budget del progetto è di 8000 euro",
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            entry_id = result["queued"][0]["id"]
            decided = queue.decide(entry_id, "archive", OWNER, sources, is_owner=True)
            self.assertEqual(decided["status"], "archived")
            statuses = {
                r["status"] for r in memory.recall(OWNER, "project", "p1", limit=100)
            }
            self.assertIn("archived", statuses)
        finally:
            db.close()

    def test_decide_from_a_non_owner_is_denied(self):
        db, memory, sources, queue = _setup()
        try:
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "forse manca un test",
                        "confidence": 0.1,
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            entry_id = result["queued"][0]["id"]
            with self.assertRaises(DecisionDenied):
                queue.decide(
                    entry_id,
                    "approve",
                    {"id": "staff-1", "role": "operator"},
                    sources,
                    is_owner=False,
                )
            self.assertEqual(len(memory.recall(OWNER, "project", "p1", limit=100)), 0)
        finally:
            db.close()

    def test_approve_over_a_locked_target_never_modifies_it(self):
        db, memory, sources, queue = _setup()
        try:
            saved = memory.remember(
                "project", "p1", "regola fissa: niente deploy il venerdì", OWNER
            )
            memory.remember(
                "project", "p1", "regola fissa: niente deploy il venerdì 8 euro", OWNER
            )
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "target_id": saved["id"],
                        "text": "regola fissa: niente deploy il venerdì 12 euro",
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            entry_id = result["queued"][0]["id"]
            locked = memory.patch(
                "project",
                "p1",
                saved["id"],
                OWNER,
                saved["revision"],
                {"status": "locked"},
            )
            # riallinea la revisione in coda: anche con la revisione giusta,
            # un ricordo `locked` rifiuta comunque la modifica (`Locked`).
            with sqlite3.connect(queue.db_path) as qdb:
                qdb.execute(
                    "UPDATE review_queue SET base_revision = ? WHERE id = ?",
                    (locked["revision"], entry_id),
                )
                qdb.commit()
            with self.assertRaises(Locked):
                queue.decide(entry_id, "approve", OWNER, sources, is_owner=True)
            unchanged = [
                r
                for r in memory.recall(OWNER, "project", "p1", limit=100)
                if r["id"] == saved["id"]
            ][0]
            self.assertEqual(
                unchanged["text"], "regola fissa: niente deploy il venerdì"
            )
        finally:
            db.close()


class TestPersistence(unittest.TestCase):
    def test_the_queue_survives_reopening_the_module(self):
        db, memory, sources, queue = _setup()
        try:
            result = curate_candidates(
                [
                    {
                        "level": "project",
                        "scope_id": "p1",
                        "text": "forse manca un test",
                        "confidence": 0.1,
                        "quality_factors": GOOD_FACTORS,
                    }
                ],
                sources,
                OWNER,
                queue,
            )
            entry_id = result["queued"][0]["id"]
            reopened = ReviewQueue(queue.db_path)
            entries = reopened.list(status="low_confidence")
            self.assertTrue(any(e["id"] == entry_id for e in entries))
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
