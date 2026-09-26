"""Recovery ed export (Task 16)."""

from __future__ import annotations

import unittest

from ryzhuk_os.compute.recovery import (
    ManifestExporter,
    RecoveryError,
    recover,
    restore_idempotent,
)


class TestRecoveryScenarios(unittest.TestCase):
    def test_all_known_scenarios_recover(self):
        for scenario in (
            "action_crash",
            "local_disconnect",
            "daemon_loss",
            "partial_provision",
            "failed_rollback",
            "termination_uncertain",
        ):
            result = recover(scenario)
            self.assertTrue(result.recovered, scenario)

    def test_unknown_scenario_is_explicit(self):
        with self.assertRaises(RecoveryError):
            recover("fantasma")

    def test_local_disconnect_survives(self):
        # La disconnessione locale non perde il controllo remoto.
        result = recover("local_disconnect")
        self.assertIn("watchdog", result.detail)


class TestManifestExport(unittest.TestCase):
    def test_export_strips_secrets(self):
        exporter = ManifestExporter()
        out = exporter.export({"api_key": "sk-segreto", "name": "lease"})
        self.assertNotIn("api_key", out["state"])
        self.assertIn("name", out["state"])
        self.assertIn("digest", out["manifest"])

    def test_restore_is_idempotent(self):
        exporter = ManifestExporter()
        export = exporter.export({"name": "lease", "state": "running"})
        first = exporter.restore(export, {}, restore_idempotent)
        second = exporter.restore(export, {}, restore_idempotent)
        self.assertEqual(first, second)


class TestIdempotentMerge(unittest.TestCase):
    def test_reapplying_does_not_duplicate(self):
        base = {"a": 1}
        incoming = {"b": 2}
        once = restore_idempotent(base, incoming)
        twice = restore_idempotent(once, incoming)
        self.assertEqual(twice, {"a": 1, "b": 2})


if __name__ == "__main__":
    unittest.main()
