"""Il catalogo dei tool (§10) collegato al server e allo stato autorevole."""

import tempfile
import unittest
from pathlib import Path

from agenthub.contracts.common import ContractValidationError
from agenthub.store import Store
from agenthub.tool_catalog import ToolCatalog, ToolManifestRecord, builtin_records


class TestBuiltinCatalog(unittest.TestCase):
    def test_every_builtin_manifest_is_complete_and_has_a_description(self):
        records = builtin_records()
        self.assertGreaterEqual(len(records), 8)
        for record in records:
            self.assertTrue(record.inputs)
            self.assertTrue(record.outputs)
            self.assertTrue(record.required_capabilities)
            self.assertTrue(record.description, f"senza descrizione: {record.name}")
            self.assertNotEqual(record.tool_class, "quarantine")

    def test_names_are_unique(self):
        names = [record.name for record in builtin_records()]
        self.assertEqual(len(names), len(set(names)))


class TestToolCatalog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "hub.sqlite3")
        self.catalog = ToolCatalog(self.store.contracts)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_first_run_seeds_the_catalog_and_it_survives(self):
        rows = self.catalog.status()
        self.assertEqual(len(rows), len(builtin_records()))
        self.assertTrue(all(row["breakerState"] == "closed" for row in rows))
        # un secondo catalogo sulla stessa banca dati non semina due volte
        again = ToolCatalog(self.store.contracts)
        self.assertEqual(len(again.status()), len(rows))

    def test_a_registered_manifest_starts_quarantined(self):
        record = self.catalog.register({"name": "mio-tool", "inputs": ["a"], "outputs": ["b"]})
        self.assertEqual(record.tool_class, "quarantine")
        self.assertIn(
            "mio-tool", [item.name for item in self.store.contracts.list("tool-manifest")]
        )
        row = next(item for item in self.catalog.status() if item["name"] == "mio-tool")
        self.assertEqual(row["toolClass"], "quarantine")

    def test_registering_without_inputs_or_outputs_is_refused(self):
        with self.assertRaises(ContractValidationError):
            self.catalog.register({"name": "rotto", "inputs": [], "outputs": []})

    def test_promote_and_quarantine_are_written_down(self):
        self.catalog.status()  # il catalogo si semina alla prima lettura
        promoted = self.catalog.set_class("fs-read", "office-pack")
        self.assertEqual(promoted.tool_class, "office-pack")
        row = next(item for item in self.catalog.status() if item["name"] == "fs-read")
        self.assertEqual(row["toolClass"], "office-pack")
        quarantined = self.catalog.set_class("fs-read", "quarantine", "sorgente non verificato")
        self.assertEqual(quarantined.tool_class, "quarantine")
        row = next(item for item in self.catalog.status() if item["name"] == "fs-read")
        self.assertEqual(row["toolClass"], "quarantine")

    def test_an_unknown_tool_or_class_is_refused(self):
        with self.assertRaises(ContractValidationError):
            self.catalog.set_class("non-esiste", "core-trusted")
        with self.assertRaises(ContractValidationError):
            self.catalog.set_class("fs-read", "fidato-per-finta")

    def test_the_breaker_opens_after_failures_and_can_be_reset(self):
        for _ in range(5):
            self.catalog.registry.record_tool_failure("fs-read")
        row = next(item for item in self.catalog.status() if item["name"] == "fs-read")
        self.assertTrue(row["breakerOpen"])
        self.assertEqual(row["breakerState"], "open")
        result = self.catalog.reset_breaker("fs-read")
        self.assertFalse(result["breakerOpen"])
        self.assertEqual(result["breakerState"], "closed")

    def test_a_stored_manifest_is_a_contract_with_a_revision(self):
        self.catalog.status()  # semina il catalogo di base
        saved = self.store.contracts.get("tool-manifest", "shell-run")
        self.assertIsInstance(saved, ToolManifestRecord)
        self.assertEqual(saved.revision, 1)
        expected = next(record for record in builtin_records() if record.name == "shell-run")
        self.assertEqual(saved.description, expected.description)

    def test_summary_counts_quarantine_and_consent(self):
        self.catalog.register({"name": "solo-mio", "inputs": ["a"], "outputs": ["b"]})
        summary = self.catalog.summary()
        self.assertEqual(summary["total"], len(builtin_records()) + 1)
        self.assertEqual(summary["quarantined"], 1)
        self.assertGreater(summary["needsConsent"], 0)
