"""S17: ponte ccusage col programma finto (piano «Plancia della squadra», criteri 7 e 13).

Richiesta, risposta, timeout ed errore si provano con `tests/fakes/fake_ccusage.py`: mai il
binario vero, mai la rete, mai la telemetria di ccusage.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ryzhuk_os import permissions
from ryzhuk_os.ccusage_bridge import (
    CCUSAGE_PERMISSION,
    CCUSAGE_TOOL,
    CCUSAGE_VERSION,
    CcusageBridge,
    ccusage_manifest,
)
from ryzhuk_os.contracts.bridge import (
    DENIED,
    FAILED,
    INVALID_OUTPUT,
    INVALID_REQUEST,
    NOT_INSTALLED,
    TIMEOUT,
    VERSION_MISMATCH,
)
from ryzhuk_os.gate import Gate
from ryzhuk_os.store import Store
from tests.fakes import program

AGENT_ON = {"id": "a1", "name": "Prova", "params": {"permessi": {CCUSAGE_PERMISSION: "on"}}}
AGENT_DEFAULT = {"id": "a2", "name": "Senza permesso", "params": {}}


class CcusageCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "db" / "hub.sqlite3")
        self.gate = Gate(self.store, lambda _event: None)
        self.store.tools.set_class(CCUSAGE_TOOL, "project-pack", "prova")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def bridge(self, *options, timeout=10.0):
        return CcusageBridge(
            self.gate,
            self.store.tools,
            program=program("fake_ccusage", *options),
            timeout_seconds=timeout,
        )


class TestCcusageBridge(CcusageCase):
    def test_request_and_response(self):
        response = self.bridge().run(AGENT_ON, "daily", {"agent": "codex"})
        self.assertTrue(response.ok, response.error)
        self.assertEqual(response.bridge, "ccusage")
        self.assertEqual(response.result["totals"]["costUSD"], 0.42)

    def test_the_command_line_is_offline_json_with_the_agent_first(self):
        bridge = self.bridge("--fake-mode=argv")
        response = bridge.run(AGENT_ON, "monthly", {"agent": "gemini", "since": "20261201"})
        self.assertEqual(
            response.result["argv"],
            ["gemini", "monthly", "--json", "--offline", "--since", "20261201"],
        )

    def test_telemetry_is_off_and_no_secret_reaches_the_program(self):
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "sk-finta"}):
            env = self.bridge("--fake-mode=env").run(AGENT_ON, "daily").result["env"]
        self.assertEqual(env.get("CCUSAGE_TELEMETRY_DISABLED"), "1")
        self.assertNotIn("OPENAI_API_KEY", env)

    def test_timeout_stops_the_program(self):
        response = self.bridge("--fake-mode=slow", timeout=0.5).run(AGENT_ON, "daily")
        self.assertEqual(response.error.code, TIMEOUT)

    def test_an_exit_code_is_a_typed_error(self):
        response = self.bridge("--fake-mode=crash").run(AGENT_ON, "daily")
        self.assertEqual(response.error.code, FAILED)
        self.assertIn("failed to read usage data", response.error.message)

    def test_output_that_is_not_json_is_rejected(self):
        response = self.bridge("--fake-mode=garbage").run(AGENT_ON, "daily")
        self.assertEqual(response.error.code, INVALID_OUTPUT)

    def test_another_version_is_refused(self):
        response = self.bridge("--fake-version=20.1.3").run(AGENT_ON, "daily")
        self.assertEqual(response.error.code, VERSION_MISMATCH)

    def test_a_missing_program_says_so(self):
        missing = str(Path(self.tmp.name) / "manca" / "ccusage.exe")
        bridge = CcusageBridge(self.gate, self.store.tools, program=[missing])
        self.assertEqual(bridge.run(AGENT_ON, "daily").error.code, NOT_INSTALLED)

    def test_invalid_requests_never_start_the_program(self):
        cases = [
            ("blocks", {}),
            ("daily", {"agent": "--help"}),
            ("daily", {"since": "ieri"}),
            ("daily", {"since": "20261201\n"}),
            ("daily", {"extra": True}),
            ("daily", ["codex"]),
        ]
        with mock.patch("ryzhuk_os.bridge_process.subprocess.Popen") as spawn:
            for command, arguments in cases:
                with self.subTest(command=command, arguments=arguments):
                    response = self.bridge().run(AGENT_ON, command, arguments)
                    self.assertEqual(response.error.code, INVALID_REQUEST)
        spawn.assert_not_called()


class TestCcusagePermissionAndCatalog(CcusageCase):
    def test_the_permission_exists_and_is_off_by_default(self):
        self.assertEqual(permissions.BY_KEY[CCUSAGE_PERMISSION].default, permissions.OFF)

    def test_denied_without_permission_and_audited(self):
        with mock.patch("ryzhuk_os.bridge_process.subprocess.Popen") as spawn:
            response = self.bridge().run(AGENT_DEFAULT, "daily")
        spawn.assert_not_called()
        self.assertEqual(response.error.code, DENIED)
        self.assertEqual(self.store.audit(kind=CCUSAGE_PERMISSION)[0]["outcome"], "rifiutato")

    def test_quarantined_is_denied_even_with_permission(self):
        self.store.tools.set_class(CCUSAGE_TOOL, "quarantine", "prova")
        response = self.bridge().run(AGENT_ON, "daily")
        self.assertEqual(response.error.code, DENIED)
        self.assertIn("quarantena", response.error.message)

    def test_the_store_lists_ccusage_in_quarantine_at_first_start(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "hub.sqlite3")
            try:
                row = next(r for r in store.tools.status() if r["name"] == CCUSAGE_TOOL)
            finally:
                store.close()
        self.assertEqual(row["version"], CCUSAGE_VERSION)
        self.assertEqual(row["toolClass"], "quarantine")
        self.assertFalse(row["network"])
        self.assertEqual(ccusage_manifest()["license"], "MIT")


if __name__ == "__main__":
    unittest.main()
