"""T-011a criterio 1, 4, 7: catalogo locale da Ollama, senza rete diretta."""

import json
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.local_catalog_sync import (
    DEFAULT_LOCAL_CAPABILITIES,
    FALLBACK_CAPABILITIES,
    VRAM_WARNING,
    load_capabilities,
    local_catalog_entries,
)


class TestLoadCapabilities(unittest.TestCase):
    def test_creates_default_file_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "local_models.json"
            self.assertFalse(path.exists())
            caps = load_capabilities(path)
            self.assertTrue(path.exists())
            self.assertEqual(
                caps["qwen3.5:9b"], DEFAULT_LOCAL_CAPABILITIES["qwen3.5:9b"]
            )

    def test_reads_existing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "local_models.json"
            path.write_text(
                json.dumps({"mio-modello": ["coding-light"]}), encoding="utf-8"
            )
            caps = load_capabilities(path)
            self.assertEqual(caps["mio-modello"], ("coding-light",))

    def test_unknown_capability_in_file_is_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "local_models.json"
            path.write_text(json.dumps({"m": ["not-a-real-alias"]}), encoding="utf-8")
            caps = load_capabilities(path)
            self.assertEqual(caps["m"], FALLBACK_CAPABILITIES)


class TestLocalCatalogEntries(unittest.TestCase):
    def test_ollama_off_returns_no_entries(self):
        self.assertEqual(local_catalog_entries([], {}), ())

    def test_entries_are_free_zdr_and_carry_declared_capabilities(self):
        installed = [{"name": "qwen3.5:9b", "size": 6_600_000_000}]
        entries = local_catalog_entries(installed, DEFAULT_LOCAL_CAPABILITIES)
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertTrue(entry.free)
        self.assertTrue(entry.zdr)
        self.assertEqual(entry.cost_tier, "free")
        self.assertEqual(entry.provider, "Ollama")
        self.assertEqual(entry.capabilities, DEFAULT_LOCAL_CAPABILITIES["qwen3.5:9b"])

    def test_unknown_model_falls_back_to_balanced_general(self):
        installed = [{"name": "RyzhukAI:latest", "size": 9_000_000_000}]
        entries = local_catalog_entries(installed, DEFAULT_LOCAL_CAPABILITIES)
        self.assertEqual(entries[0].capabilities, FALLBACK_CAPABILITIES)

    def test_model_bigger_than_vram_gets_a_warning_not_an_error(self):
        installed = [{"name": "RyzhukAI:latest", "size": 9 * 1024**3}]
        entries = local_catalog_entries(installed, {}, vram_gb=8)
        self.assertEqual(entries[0].warning, VRAM_WARNING)

    def test_model_that_fits_vram_has_no_warning(self):
        installed = [{"name": "qwen3.5:9b", "size": 6 * 1024**3}]
        entries = local_catalog_entries(installed, {}, vram_gb=8)
        self.assertEqual(entries[0].warning, "")

    def test_no_vram_information_means_no_warning(self):
        installed = [{"name": "RyzhukAI:latest", "size": 9 * 1024**3}]
        entries = local_catalog_entries(installed, {}, vram_gb=None)
        self.assertEqual(entries[0].warning, "")

    def test_entries_without_a_name_are_skipped(self):
        entries = local_catalog_entries([{"size": 123}], {})
        self.assertEqual(entries, ())


if __name__ == "__main__":
    unittest.main()
