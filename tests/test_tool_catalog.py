"""Il catalogo dei tool (§10) collegato al server e allo stato autorevole."""

import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.capability_registry import CapabilityRegistry
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.tools import BreakerStateRecord
from ryzhuk_os.resilience import CircuitOpenError
from ryzhuk_os.store import Store
from ryzhuk_os.tool_catalog import ToolCatalog, ToolManifestRecord, builtin_records


class FakeClock:
    """Un orologio che si puo' spostare: serve per il tempo di recupero."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class TestBuiltinCatalog(unittest.TestCase):
    def test_every_builtin_manifest_is_complete_and_has_a_description(self):
        records = builtin_records()
        self.assertGreaterEqual(len(records), 8)
        for record in records:
            self.assertTrue(record.inputs)
            self.assertTrue(record.outputs)
            self.assertTrue(record.required_capabilities)
            self.assertTrue(record.description, f"senza descrizione: {
                    record.name}")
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
        record = self.catalog.register(
            {"name": "mio-tool", "inputs": ["a"], "outputs": ["b"]}
        )
        self.assertEqual(record.tool_class, "quarantine")
        self.assertIn(
            "mio-tool",
            [item.name for item in self.store.contracts.list("tool-manifest")],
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
        quarantined = self.catalog.set_class(
            "fs-read", "quarantine", "sorgente non verificato"
        )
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
        expected = next(
            record for record in builtin_records() if record.name == "shell-run"
        )
        self.assertEqual(saved.description, expected.description)

    def test_summary_counts_quarantine_and_consent(self):
        self.catalog.register({"name": "solo-mio", "inputs": ["a"], "outputs": ["b"]})
        summary = self.catalog.summary()
        self.assertEqual(summary["total"], len(builtin_records()) + 1)
        self.assertEqual(summary["quarantined"], 1)
        self.assertGreater(summary["needsConsent"], 0)


class TestBreakerPersistence(unittest.TestCase):
    """Il breaker e' salvato: un riavvio non deve azzerare un guasto.

    Il tempo che resta e' relativo di proposito: un istante di ``monotonic``
    non significa piu' niente dopo un riavvio.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "hub.sqlite3"
        self.store = Store(self.path)
        self.clock = FakeClock()
        self.catalog = ToolCatalog(
            self.store.contracts,
            CapabilityRegistry(
                clock=self.clock, failure_threshold=2, recovery_timeout=10.0
            ),
        )
        self.catalog.status()  # semina il catalogo di base

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _open_the_breaker(self):
        self.catalog.record_failure("fs-read")
        self.catalog.record_failure("fs-read")

    def test_a_failure_is_counted_and_saved(self):
        self.catalog.record_failure("fs-read")
        saved = self.store.contracts.get("breaker-state", "fs-read")
        self.assertIsInstance(saved, BreakerStateRecord)
        self.assertEqual(saved.failures, 1)
        self.assertEqual(saved.state, "closed")
        self.assertEqual(saved.schema_version, "1.0")

    def test_the_breaker_opens_after_the_threshold(self):
        self._open_the_breaker()
        row = next(item for item in self.catalog.status() if item["name"] == "fs-read")
        self.assertTrue(row["breakerOpen"])
        self.assertEqual(row["breakerState"], "open")
        self.assertEqual(row["breakerFailures"], 2)
        self.assertAlmostEqual(row["breakerSecondsLeft"], 10.0, places=1)

    def test_an_open_breaker_survives_a_restart(self):
        self._open_the_breaker()
        self.store.close()
        riaperto = Store(self.path)
        try:
            catalogo = ToolCatalog(
                riaperto.contracts, CapabilityRegistry(clock=FakeClock())
            )
            row = next(item for item in catalogo.status() if item["name"] == "fs-read")
            self.assertTrue(
                row["breakerOpen"], "il breaker deve restare aperto dopo il riavvio"
            )
            self.assertEqual(row["breakerState"], "open")
        finally:
            riaperto.close()

    def test_after_the_window_a_success_closes_it_and_that_is_saved(self):
        self._open_the_breaker()
        self.clock.now = 11.0
        self.assertEqual(self.catalog.call("fs-read", lambda: "ok"), "ok")
        self.assertEqual(
            self.store.contracts.get("breaker-state", "fs-read").state, "closed"
        )
        self.store.close()
        riaperto = Store(self.path)
        try:
            catalogo = ToolCatalog(
                riaperto.contracts, CapabilityRegistry(clock=FakeClock())
            )
            row = next(item for item in catalogo.status() if item["name"] == "fs-read")
            self.assertFalse(row["breakerOpen"])
            self.assertEqual(row["breakerFailures"], 0)
        finally:
            riaperto.close()

    def test_a_half_open_state_is_restored_as_half_open(self):
        self.store.contracts.save(
            BreakerStateRecord(id="fs-read", state="half_open", failures=1)
        )
        self.store.close()
        riaperto = Store(self.path)
        try:
            catalogo = ToolCatalog(
                riaperto.contracts, CapabilityRegistry(clock=FakeClock())
            )
            row = next(item for item in catalogo.status() if item["name"] == "fs-read")
            self.assertEqual(row["breakerState"], "half_open")
            self.assertFalse(row["breakerOpen"])
            self.assertEqual(row["breakerFailures"], 1)
        finally:
            riaperto.close()

    def test_an_open_breaker_refuses_without_running_the_tool(self):
        eseguito = []
        self._open_the_breaker()
        with self.assertRaises(CircuitOpenError):
            self.catalog.call("fs-read", lambda: eseguito.append(True))
        self.assertEqual(eseguito, [], "il tool non deve essere eseguito")

    def test_after_the_recovery_window_one_attempt_passes(self):
        self._open_the_breaker()
        self.clock.now = 11.0
        self.assertEqual(self.catalog.call("fs-read", lambda: "ok"), "ok")

    def test_a_success_closes_the_breaker_and_is_saved(self):
        self._open_the_breaker()
        self.clock.now = 11.0
        self.catalog.call("fs-read", lambda: "ok")
        saved = self.store.contracts.get("breaker-state", "fs-read")
        self.assertEqual(saved.state, "closed")
        self.assertEqual(saved.failures, 0)

    def test_a_failure_through_call_opens_the_breaker(self):
        def rotto():
            raise RuntimeError("il tool e' caduto")

        with self.assertRaises(RuntimeError):
            self.catalog.call("fs-read", rotto)
        with self.assertRaises(RuntimeError):
            self.catalog.call("fs-read", rotto)
        saved = self.store.contracts.get("breaker-state", "fs-read")
        self.assertEqual(saved.state, "open")
        self.assertEqual(saved.failures, 2)

    def test_resetting_the_breaker_is_saved_too(self):
        self._open_the_breaker()
        self.catalog.reset_breaker("fs-read")
        self.assertEqual(
            self.store.contracts.get("breaker-state", "fs-read").state, "closed"
        )
        self.store.close()
        riaperto = Store(self.path)
        try:
            catalogo = ToolCatalog(
                riaperto.contracts, CapabilityRegistry(clock=FakeClock())
            )
            row = next(item for item in catalogo.status() if item["name"] == "fs-read")
            self.assertFalse(row["breakerOpen"])
            self.assertEqual(row["breakerFailures"], 0)
        finally:
            riaperto.close()

    def test_an_unknown_tool_cannot_be_called(self):
        with self.assertRaises(ContractValidationError):
            self.catalog.call("non-esiste", lambda: "ok")
