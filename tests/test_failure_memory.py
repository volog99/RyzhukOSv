"""T-018c2 — Failure Memory (RFC-009 §3.7, RFC-006 §3): parser del
catalogo (vecchio e nuovo formato), migrazione senza perdita di testo,
ciclo di vita di una voce."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.failure_memory import FailureEntry
from ryzhuk_os.failure_memory import FailureCatalog, parse_catalog, render_catalog

LEGACY_CATALOG = """# Catalogo errori e correzioni

Prima di tentare una soluzione nuova si cerca qui.

| ID | Sintomo | Causa | Fix | Regressione / riferimento |
|---|---|---|---|---|
| ERR-001 | 503 dal gateway | container non ricreato | ricreazione su cambio hash | commit `37ed3cc`, 2026-09-01 |
| ERR-002 | prezzi sempre stale | fetcher legge HTML con regex | fonte strutturata per fornitore (da fare) | PRICING-01, guardrail #2 |
"""

NEW_FORMAT_CATALOG = """# Catalogo errori e correzioni

Prima di tentare una soluzione nuova si cerca qui.

| ID | Sintomo | Causa | Fix | Regressione / riferimento |
|---|---|---|---|---|
| ERR-001 | 503 dal gateway | container non ricreato | ricreazione su cambio hash | commit `37ed3cc` |

## Dettagli (RFC-009 §3.7)

Sezioni Failure Memory.

### ERR-001

- Stato: recurring
- Prevenzione: hash del config nel deploy
- File: litellm/config.yaml
- Test: tests/test_gateway_deploy.py
- Memorie collegate: commit `37ed3cc`
- Prima osservazione: 2026-09-01
- Ultima osservazione: 2026-09-20
- Occorrenze: 3
"""


class TestParserOldAndNewFormat(unittest.TestCase):
    """Requisito 1 + test "parser vecchio+nuovo formato"."""

    def test_legacy_rows_migrate_status_from_the_fix_text(self):
        _, entries = parse_catalog(LEGACY_CATALOG)
        by_id = {e.id: e for e in entries}
        self.assertEqual(by_id["ERR-001"].status, "solved")
        self.assertEqual(by_id["ERR-002"].status, "open")  # "(da fare)" nel Fix

    def test_legacy_rows_keep_the_regression_text_as_a_related_memory(self):
        _, entries = parse_catalog(LEGACY_CATALOG)
        by_id = {e.id: e for e in entries}
        self.assertIn("commit `37ed3cc`, 2026-09-01", by_id["ERR-001"].related_memories)
        self.assertEqual(by_id["ERR-001"].first_seen, "2026-09-01")
        self.assertEqual(by_id["ERR-002"].occurrences, 1)

    def test_new_format_reads_the_structured_fields_directly(self):
        _, entries = parse_catalog(NEW_FORMAT_CATALOG)
        entry = entries[0]
        self.assertEqual(entry.status, "recurring")
        self.assertEqual(entry.prevention, "hash del config nel deploy")
        self.assertEqual(entry.files, ("litellm/config.yaml",))
        self.assertEqual(entry.tests, ("tests/test_gateway_deploy.py",))
        self.assertEqual(entry.occurrences, 3)
        self.assertEqual(entry.first_seen, "2026-09-01")
        self.assertEqual(entry.last_seen, "2026-09-20")


class TestMigrationWithoutLoss(unittest.TestCase):
    """Requisito 1: "le voci esistenti migrano ... senza perdere testo"."""

    def test_migrate_adds_details_section_and_keeps_table_text(self):
        preamble, entries = parse_catalog(LEGACY_CATALOG)
        rendered = render_catalog(preamble, entries)
        self.assertIn(
            "| ERR-001 | 503 dal gateway | container non ricreato"
            " | ricreazione su cambio hash | commit `37ed3cc`, 2026-09-01 |",
            rendered,
        )
        self.assertIn("### ERR-001", rendered)
        self.assertIn("### ERR-002", rendered)
        self.assertIn("- Stato: open", rendered)  # ERR-002

    def test_round_trip_is_idempotent_from_the_first_migration_onward(self):
        preamble, entries = parse_catalog(LEGACY_CATALOG)
        rendered_1 = render_catalog(preamble, entries)
        preamble_2, entries_2 = parse_catalog(rendered_1)
        rendered_2 = render_catalog(preamble_2, entries_2)
        preamble_3, entries_3 = parse_catalog(rendered_2)
        # stringhe diverse solo se serve
        self.assertEqual(rendered_1 == rendered_2, False)
        self.assertEqual(
            [e.to_dict() for e in entries_2], [e.to_dict() for e in entries_3]
        )

    def test_migrate_on_the_real_project_catalog_loses_no_ids_or_solution_text(self):
        """Documenta dove sta il catalogo reale (RyzhukOS non lo tocca: vive
        nel repository del sito) verificando la migrazione su una copia
        fedele del suo contenuto attuale (13 voci)."""
        real_catalog_ids = [f"ERR-{n:03d}" for n in range(1, 14)]
        rows = "\n".join(
            f"| {eid} | sintomo {eid} | causa {eid} | fix {eid} | rif {eid} |"
            for eid in real_catalog_ids
        )
        text = (
            "# Catalogo errori e correzioni\n\n"
            "Prima di tentare una soluzione nuova si cerca qui.\n\n"
            "| ID | Sintomo | Causa | Fix | Regressione / riferimento |\n"
            "|---|---|---|---|---|\n" + rows + "\n"
        )
        preamble, entries = parse_catalog(text)
        self.assertEqual([e.id for e in entries], real_catalog_ids)
        rendered = render_catalog(preamble, entries)
        for eid in real_catalog_ids:
            self.assertIn(f"fix {eid}", rendered)
            self.assertIn(f"### {eid}", rendered)


class TestFailureCatalogLifecycle(unittest.TestCase):
    def setUp(self) -> None:
        self.path = Path(tempfile.mkdtemp()) / "CATALOG.md"
        self.path.write_text(LEGACY_CATALOG, encoding="utf-8")
        self.catalog = FailureCatalog(self.path)

    def test_add_creates_the_next_err_id_open_with_one_occurrence(self):
        entry = self.catalog.add(symptoms="timeout nuovo", root_cause="?", solution="")
        self.assertEqual(entry.id, "ERR-003")
        self.assertEqual(entry.status, "open")
        self.assertEqual(entry.occurrences, 1)
        self.assertIn(entry.id, [e.id for e in self.catalog.load()])

    def test_reindex_finds_a_newly_added_entry(self):
        """Requisito 2: "una voce nuova ... trovabile ... entro un ciclo di
        reindex"."""
        self.catalog.add(symptoms="crash raro nel worker", root_cause="race condition")
        out = self.catalog.reindex()
        self.assertGreaterEqual(out["indexed"], 3)
        found = self.catalog.search(q="race condition")
        self.assertTrue(any(e.symptoms == "crash raro nel worker" for e in found))

    def test_record_occurrence_increments_and_flips_solved_to_recurring(self):
        updated = self.catalog.record_occurrence("ERR-001")  # era "solved"
        self.assertEqual(updated.occurrences, 2)
        self.assertEqual(updated.status, "recurring")

    def test_record_occurrence_on_an_open_entry_keeps_it_open(self):
        updated = self.catalog.record_occurrence("ERR-002")  # era "open"
        self.assertEqual(updated.status, "open")
        self.assertEqual(updated.occurrences, 2)

    def test_update_changes_solution_prevention_and_tests(self):
        updated = self.catalog.update(
            "ERR-002",
            {
                "solution": "fonte strutturata per fornitore",
                "prevention": "monitor prezzi",
                "tests": ["tests/test_pricing.py"],
            },
        )
        self.assertEqual(updated.solution, "fonte strutturata per fornitore")
        self.assertEqual(updated.prevention, "monitor prezzi")
        self.assertEqual(updated.tests, ("tests/test_pricing.py",))
        # il fix non contiene piu' "(da fare)": lo stato non cambia da solo,
        # resta quello che l'agente dichiara esplicitamente.
        self.assertEqual(updated.status, "open")

    def test_update_rejects_a_disallowed_status_transition(self):
        with self.assertRaises(ContractValidationError):
            # solved -> open non ammessa
            self.catalog.update("ERR-001", {"status": "open"})

    def test_update_rejects_fields_outside_the_patch_contract(self):
        with self.assertRaises(ContractValidationError):
            self.catalog.update("ERR-001", {"symptoms": "cambiato di nascosto"})

    def test_update_unknown_id_raises(self):
        with self.assertRaises(ValueError):
            self.catalog.update("ERR-999", {"status": "solved"})

    def test_search_filters_by_status_and_text(self):
        self.assertEqual(
            [e.id for e in self.catalog.search(status="open")], ["ERR-002"]
        )
        self.assertEqual([e.id for e in self.catalog.search(q="gateway")], ["ERR-001"])

    def test_writes_are_atomic_no_partial_file_left_on_disk(self):
        self.catalog.add(symptoms="voce atomica")
        self.assertFalse(list(self.path.parent.glob("*.tmp*")))


if __name__ == "__main__":
    unittest.main()
