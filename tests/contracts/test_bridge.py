"""Contratto comune dei ponti P e ponte Weave col programma finto (S05).

Spec «Plancia della squadra», sez. 9 (riga `contracts/bridge.py`) e 10.1 (modo
P): richiesta, risposta, timeout ed errore si provano con `tests/fakes/fake_weave.py`.
Mai il binario vero, mai la rete.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import jsonschema

from ryzhuk_os import bridge_process, permissions
from ryzhuk_os.contracts.bridge import (
    BAD_ARGUMENTS,
    BAD_COMMAND,
    BAD_TIMEOUT,
    DENIED,
    ERROR_CODES,
    FAILED,
    FAILED_WITH_RESULT,
    FAILED_WITHOUT_ERROR,
    INVALID_OUTPUT,
    INVALID_REQUEST,
    NOT_INSTALLED,
    OK_WITH_ERROR,
    TIMEOUT,
    VERSION_MISMATCH,
    BridgeError,
    BridgeRequest,
    BridgeResponse,
)
from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.gate import Gate
from ryzhuk_os.store import Store
from ryzhuk_os.tool_catalog import ToolCatalog, builtin_records
from ryzhuk_os.weave_bridge import (
    WEAVE_PERMISSION,
    WEAVE_PROGRAM_ENV,
    WEAVE_TOOL,
    WEAVE_VERSION,
    WeaveBridge,
    weave_manifest,
    weave_record,
)
from tests.fakes import program

SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "schemas" / "contracts" / "bridge-message.schema.json"
)


def make_request(**overrides):
    base = {
        "request_id": "req-1",
        "bridge": "weave",
        "program_version": "0.7.1",
        "command": "summary",
        "arguments": {"file": "mod.py"},
        "timeout_seconds": 5.0,
    }
    base.update(overrides)
    return BridgeRequest(**base)


def make_response(**overrides):
    base = {
        "request_id": "req-1",
        "bridge": "weave",
        "ok": True,
        "result": {"conflict_count": 0},
        "exit_code": 0,
    }
    base.update(overrides)
    return BridgeResponse(**base)


class TestBridgeRequest(unittest.TestCase):
    def test_round_trip(self):
        request = make_request()
        self.assertEqual(decode_contract(encode_contract(request)), request)
        self.assertEqual(request.to_dict()["kind"], "request")

    def test_a_command_is_one_lowercase_word(self):
        for command in ("", " ", "Summary", "-x", "--json", "a b", "summary;rm", "x" * 70):
            with self.subTest(command=command):
                with self.assertRaises(ContractValidationError) as caught:
                    make_request(command=command)
                self.assertEqual(str(caught.exception), BAD_COMMAND)

    def test_arguments_are_a_json_object(self):
        for arguments in (["mod.py"], "mod.py", {1: "x"}, {"x": {1, 2}}, {"x": float("nan")}):
            with self.subTest(arguments=arguments):
                with self.assertRaises(ContractValidationError) as caught:
                    make_request(arguments=arguments)
                self.assertEqual(str(caught.exception), BAD_ARGUMENTS)

    def test_empty_arguments_are_an_empty_object(self):
        self.assertEqual(make_request(arguments=None).arguments, {})
        self.assertEqual(make_request(arguments={}).arguments, {})

    def test_arguments_are_copied(self):
        arguments = {"file": "mod.py", "nested": {"a": 1}}
        request = make_request(arguments=arguments)
        arguments["nested"]["a"] = 2
        self.assertEqual(request.arguments["nested"]["a"], 1)

    def test_timeout_is_bounded(self):
        for timeout in (0, -1, 601, float("nan"), float("inf"), True, "5"):
            with self.subTest(timeout=timeout):
                with self.assertRaises(ContractValidationError) as caught:
                    make_request(timeout_seconds=timeout)
                self.assertEqual(str(caught.exception), BAD_TIMEOUT)

    def test_empty_row_is_rejected_without_crashing(self):
        with self.assertRaises(ContractValidationError):
            BridgeRequest.from_dict({})

    def test_bridge_and_version_are_required(self):
        with self.assertRaises(ContractValidationError):
            make_request(bridge="")
        with self.assertRaises(ContractValidationError):
            make_request(program_version=" ")


class TestBridgeResponse(unittest.TestCase):
    def test_round_trip_success_and_failure(self):
        ok = make_response()
        failed = make_response(
            ok=False, result={}, error=BridgeError(TIMEOUT, "fermato"), exit_code=None
        )
        for response in (ok, failed):
            with self.subTest(ok=response.ok):
                self.assertEqual(decode_contract(encode_contract(response)), response)
                self.assertEqual(response.to_dict()["kind"], "response")

    def test_an_error_code_that_is_not_text_is_a_validation_error(self):
        for code in (None, 7, ""):
            with self.subTest(code=code), self.assertRaises(ContractValidationError):
                BridgeError(code, "no")

    def test_success_has_no_error(self):
        with self.assertRaises(ContractValidationError) as caught:
            make_response(error=BridgeError(FAILED, "no"))
        self.assertEqual(str(caught.exception), OK_WITH_ERROR)

    def test_failure_needs_an_error_and_no_result(self):
        with self.assertRaises(ContractValidationError) as caught:
            make_response(ok=False, result={})
        self.assertEqual(str(caught.exception), FAILED_WITHOUT_ERROR)
        with self.assertRaises(ContractValidationError) as caught:
            make_response(ok=False, error=BridgeError(FAILED, "no"))
        self.assertEqual(str(caught.exception), FAILED_WITH_RESULT)

    def test_error_codes_are_typed(self):
        with self.assertRaises(ContractValidationError):
            BridgeError("boom", "messaggio")
        with self.assertRaises(ContractValidationError):
            BridgeError(FAILED, " ")
        for code in ERROR_CODES:
            self.assertEqual(BridgeError(code, "x").code, code)

    def test_failure_helper_keeps_request_id_and_bridge(self):
        response = BridgeResponse.failure(make_request(), FAILED, "uscito con 2", exit_code=2)
        self.assertEqual((response.request_id, response.bridge), ("req-1", "weave"))
        self.assertFalse(response.ok)
        self.assertEqual(response.exit_code, 2)

    def test_empty_row_is_rejected_without_crashing(self):
        with self.assertRaises(ContractValidationError):
            BridgeResponse.from_dict({})
        with self.assertRaises(ContractValidationError):
            BridgeResponse.from_dict({"requestId": "r", "bridge": "weave", "ok": False})


class TestBridgeSchema(unittest.TestCase):
    def setUp(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        self.validator = jsonschema.Draft202012Validator(schema)

    def test_the_contracts_match_the_schema(self):
        self.validator.validate(make_request().to_dict())
        self.validator.validate(make_response().to_dict())
        failed = make_response(ok=False, result={}, error=BridgeError(TIMEOUT, "fermato"))
        self.validator.validate(failed.to_dict())

    def test_the_schema_rejects_the_same_cases(self):
        bad = []
        payload = make_response().to_dict()
        payload["error"] = {"code": "failed", "message": "x"}
        bad.append(payload)
        payload = make_response(ok=False, result={}, error=BridgeError(FAILED, "x")).to_dict()
        payload["error"] = None
        bad.append(payload)
        payload = make_response(ok=False, result={}, error=BridgeError(FAILED, "x")).to_dict()
        payload["error"]["code"] = "boom"
        bad.append(payload)
        payload = make_response(ok=False, result={}, error=BridgeError(FAILED, "x")).to_dict()
        payload["result"] = {"a": 1}
        bad.append(payload)
        payload = make_request().to_dict()
        payload["command"] = "--json"
        bad.append(payload)
        payload = make_request().to_dict()
        payload["arguments"] = ["mod.py"]
        bad.append(payload)
        for payload in bad:
            with self.subTest(payload=payload):
                with self.assertRaises(jsonschema.ValidationError):
                    self.validator.validate(payload)


AGENT_ON = {"id": "agente-1", "name": "Prova", "params": {"permessi": {WEAVE_PERMISSION: "on"}}}
AGENT_DEFAULT = {"id": "agente-2", "name": "Senza permesso", "params": {}}


class BridgeCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.store = Store(base / "db" / "hub.sqlite3")
        self.root = base / "lavoro"
        self.root.mkdir()
        (self.root / "mod.py").write_bytes(b"def alpha():\n    return 1\n")
        self.gate = Gate(self.store, lambda _event: None)
        self.store.tools.set_class(WEAVE_TOOL, "project-pack", "prova")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def bridge(self, *options, timeout=10.0):
        return WeaveBridge(
            self.gate,
            self.store.tools,
            root=self.root,
            program=program("fake_weave", *options),
            timeout_seconds=timeout,
        )


class TestWeaveBridgeWithFakeProgram(BridgeCase):
    def test_request_and_response(self):
        response = self.bridge().run(AGENT_ON, "summary", {"file": "mod.py"})
        self.assertTrue(response.ok, response.error)
        self.assertEqual(response.bridge, "weave")
        self.assertEqual(response.exit_code, 0)
        self.assertEqual(response.result["file"], "mod.py")
        self.assertEqual(response.result["conflict_count"], 1)
        self.assertTrue(response.request_id)

    def test_the_command_line_asks_for_json_and_separates_the_file(self):
        response = self.bridge("--fake-mode=argv").run(
            AGENT_ON, "explain", {"file": "-mod.py", "summary": True}
        )
        self.assertTrue(response.ok, response.error)
        self.assertEqual(
            response.result["argv"], ["explain", "--json", "--summary", "--", "-mod.py"]
        )

    def test_check_with_findings_is_an_answer(self):
        response = self.bridge().run(AGENT_ON, "check", {})
        self.assertTrue(response.ok, response.error)
        self.assertEqual(response.exit_code, 1)
        self.assertEqual(response.result["verdicts"][0]["verdict"], "lost-lines")

    def test_timeout_stops_the_program(self):
        started = time.monotonic()
        response = self.bridge("--fake-mode=slow", timeout=1.0).run(
            AGENT_ON, "summary", {"file": "mod.py"}
        )
        self.assertLess(time.monotonic() - started, 20)
        self.assertFalse(response.ok)
        self.assertEqual(response.error.code, TIMEOUT)
        self.assertIn("secondi", response.error.message)

    def test_an_exit_code_is_a_typed_error(self):
        response = self.bridge("--fake-mode=crash").run(AGENT_ON, "summary", {"file": "mod.py"})
        self.assertFalse(response.ok)
        self.assertEqual(response.error.code, FAILED)
        self.assertEqual(response.exit_code, 2)
        self.assertIn("codice 2", response.error.message)
        self.assertIn("could not open repository", response.error.message)

    def test_output_that_is_not_a_json_object_is_rejected(self):
        for mode in ("garbage", "list"):
            with self.subTest(mode=mode):
                response = self.bridge("--fake-mode=" + mode).run(
                    AGENT_ON, "summary", {"file": "mod.py"}
                )
                self.assertFalse(response.ok)
                self.assertEqual(response.error.code, INVALID_OUTPUT)
                self.assertEqual(response.result, {})

    def test_a_missing_program_says_so(self):
        missing = str(Path(self.tmp.name) / "manca" / "weave.exe")
        bridge = WeaveBridge(self.gate, self.store.tools, root=self.root, program=[missing])
        response = bridge.run(AGENT_ON, "summary", {"file": "mod.py"})
        self.assertFalse(response.ok)
        self.assertEqual(response.error.code, NOT_INSTALLED)
        self.assertIn("Weave", response.error.message)

    def test_no_program_found_anywhere(self):
        with (
            mock.patch.dict(os.environ, {WEAVE_PROGRAM_ENV: ""}),
            mock.patch("ryzhuk_os.weave_bridge.shutil.which", return_value=None),
        ):
            bridge = WeaveBridge(self.gate, self.store.tools, root=self.root)
            self.assertFalse(bridge.installed())
            response = bridge.run(AGENT_ON, "summary", {"file": "mod.py"})
        self.assertEqual(response.error.code, NOT_INSTALLED)

    def test_a_different_program_is_checked_again(self):
        # La prima verifica riuscita vale solo per quel programma: se il ponte ne
        # trova un altro (PATH o RYZHUK_WEAVE_BIN cambiati), lo riverifica.
        bridge = WeaveBridge(self.gate, self.store.tools, root=self.root)
        found = [program("fake_weave"), program("fake_weave", "--fake-version=0.6.0")]
        with mock.patch("ryzhuk_os.weave_bridge.find_weave", side_effect=found):
            first = bridge.run(AGENT_ON, "summary", {"file": "mod.py"})
            second = bridge.run(AGENT_ON, "summary", {"file": "mod.py"})
        self.assertTrue(first.ok, first.error)
        self.assertEqual(second.error.code, VERSION_MISMATCH)

    def test_a_program_replaced_in_place_is_checked_again(self):
        copy = Path(self.tmp.name) / "weave_copy.py"
        source = Path(program("fake_weave")[2]).read_text(encoding="utf-8")
        copy.write_text(source, encoding="utf-8")
        bridge = WeaveBridge(
            self.gate, self.store.tools, root=self.root, program=[program("x")[0], "-I", str(copy)]
        )
        self.assertTrue(bridge.run(AGENT_ON, "summary", {"file": "mod.py"}).ok)
        copy.write_text(
            source.replace('version = "0.7.1"', 'version = "0.6.0"  # aggiornato'),
            encoding="utf-8",
        )
        response = bridge.run(AGENT_ON, "summary", {"file": "mod.py"})
        self.assertEqual(response.error.code, VERSION_MISMATCH)

    def test_an_endless_output_is_cut_and_the_program_stopped(self):
        # Il limite vale mentre si legge: il programma che non smette di scrivere
        # e' fermato appena lo supera, senza aspettare il tempo massimo.
        started = time.monotonic()
        with mock.patch.object(bridge_process, "MAX_OUTPUT_BYTES", 200_000):
            response = self.bridge("--fake-mode=flood", timeout=20.0).run(
                AGENT_ON, "summary", {"file": "mod.py"}
            )
        self.assertEqual(response.error.code, INVALID_OUTPUT)
        self.assertIn("troppo lungo", response.error.message)
        self.assertLess(time.monotonic() - started, 15.0)

    def test_the_output_limit_is_exact(self):
        # Esattamente il limite passa; un byte in piu' e' troppo lungo.
        limit = 1000
        for size, too_long in ((limit, False), (limit + 1, True)):
            argv = [
                sys.executable,
                "-I",
                "-c",
                f"import sys; sys.stdout.buffer.write(b'x' * {size})",
            ]
            with self.subTest(size=size):
                with mock.patch.object(bridge_process, "MAX_OUTPUT_BYTES", limit):
                    done = bridge_process._spawn(argv, cwd=None, timeout=20.0, extra_env=None)
                self.assertEqual(done.too_long, too_long)
                if not too_long:
                    self.assertEqual(len(done.stdout), size)

    def test_another_version_is_refused(self):
        response = self.bridge("--fake-version=0.6.0").run(AGENT_ON, "summary", {"file": "mod.py"})
        self.assertFalse(response.ok)
        self.assertEqual(response.error.code, VERSION_MISMATCH)
        self.assertIn("0.6.0", response.error.message)
        self.assertIn(WEAVE_VERSION, response.error.message)

    def test_invalid_requests_never_start_the_program(self):
        bridge = self.bridge()
        cases = (
            ("land", {}),
            ("summary", {}),
            ("summary", {"file": ""}),
            ("summary", {"file": "mod.py", "extra": 1}),
            ("summary", {"file": 3}),
            ("summary", {"file": "../fuori.py"}),
            ("summary", {"file": str(Path(self.tmp.name) / "fuori.py")}),
            ("summary", {"file": "mod\x00.py"}),
            ("explain", {"file": "mod.py", "summary": "si"}),
            ("Summary", {"file": "mod.py"}),
            ("", None),
        )
        with mock.patch("ryzhuk_os.bridge_process.subprocess.Popen") as spawn:
            for command, arguments in cases:
                with self.subTest(command=command, arguments=arguments):
                    response = bridge.run(AGENT_ON, command, arguments)
                    self.assertFalse(response.ok)
                    self.assertEqual(response.error.code, INVALID_REQUEST)
        spawn.assert_not_called()

    def test_secrets_in_the_environment_do_not_reach_the_program(self):
        with mock.patch.dict(os.environ, {"RYZHUK_FINTA_API_KEY": "sk-sentinella-123"}):
            response = self.bridge("--fake-mode=env").run(AGENT_ON, "summary", {"file": "mod.py"})
        self.assertTrue(response.ok, response.error)
        self.assertNotIn("RYZHUK_FINTA_API_KEY", response.result["env"])
        self.assertNotIn("sk-sentinella-123", json.dumps(response.result))

    def test_failures_count_on_the_breaker(self):
        self.bridge("--fake-mode=crash").run(AGENT_ON, "summary", {"file": "mod.py"})
        row = next(row for row in self.store.tools.status() if row["name"] == WEAVE_TOOL)
        self.assertEqual(row["breakerFailures"], 1)
        self.bridge().run(AGENT_ON, "summary", {"file": "mod.py"})
        row = next(row for row in self.store.tools.status() if row["name"] == WEAVE_TOOL)
        self.assertEqual(row["breakerFailures"], 0)

    def test_every_response_matches_the_schema(self):
        validator = jsonschema.Draft202012Validator(
            json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        )
        for options in ((), ("--fake-mode=crash",), ("--fake-mode=garbage",)):
            response = self.bridge(*options).run(AGENT_ON, "summary", {"file": "mod.py"})
            validator.validate(response.to_dict())


class TestWeavePermissionAndCatalog(BridgeCase):
    def test_the_weave_permission_exists_and_is_off_by_default(self):
        capability = permissions.BY_KEY[WEAVE_PERMISSION]
        self.assertEqual(capability.default, permissions.OFF)
        self.assertEqual(permissions.state(self.store, AGENT_DEFAULT, WEAVE_PERMISSION), "off")

    def test_weave_is_denied_without_its_permission_and_audited(self):
        with mock.patch("ryzhuk_os.bridge_process.subprocess.Popen") as spawn:
            response = self.bridge().run(AGENT_DEFAULT, "summary", {"file": "mod.py"})
        spawn.assert_not_called()
        self.assertFalse(response.ok)
        self.assertEqual(response.error.code, DENIED)
        rows = self.store.audit(kind=WEAVE_PERMISSION)
        self.assertEqual(rows[0]["outcome"], "rifiutato")
        self.assertEqual(rows[0]["agentId"], "agente-2")

    def test_a_granted_run_is_audited(self):
        self.bridge().run(AGENT_ON, "summary", {"file": "mod.py"})
        rows = self.store.audit(kind=WEAVE_PERMISSION)
        self.assertEqual(rows[0]["outcome"], "fatto")
        self.assertIn("summary", rows[0]["detail"])

    def test_a_quarantined_weave_is_denied_even_with_permission(self):
        self.store.tools.set_class(WEAVE_TOOL, "quarantine", "prova")
        with mock.patch("ryzhuk_os.bridge_process.subprocess.Popen") as spawn:
            response = self.bridge().run(AGENT_ON, "summary", {"file": "mod.py"})
        spawn.assert_not_called()
        self.assertEqual(response.error.code, DENIED)
        self.assertIn("quarantena", response.error.message)

    def test_the_store_lists_weave_in_the_catalog_at_first_start(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "hub.sqlite3")
            try:
                row = next(row for row in store.tools.status() if row["name"] == WEAVE_TOOL)
            finally:
                store.close()
        self.assertEqual(row["version"], WEAVE_VERSION)
        self.assertEqual(row["toolClass"], "quarantine")
        self.assertFalse(row["network"])
        self.assertEqual(row["sideEffects"], [])

    def test_a_restart_keeps_the_owner_choice(self):
        # setUp ha promosso weave: un secondo Store sulla stessa banca dati non lo
        # rimette in quarantena.
        again = Store(self.store.path)
        try:
            row = next(row for row in again.tools.status() if row["name"] == WEAVE_TOOL)
        finally:
            again.close()
        self.assertEqual(row["toolClass"], "project-pack")

    def test_opening_the_store_writes_nothing(self):
        # Il seme si scrive al primo uso del catalogo, non all'apertura: gli
        # eventi di dominio restano quelli di chi salva davvero qualcosa.
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "hub.sqlite3")
            try:
                self.assertEqual(store.contracts.events(), [])
                names = [row["name"] for row in store.tools.status()]
            finally:
                store.close()
        self.assertIn(WEAVE_TOOL, names)

    def test_a_new_version_goes_back_to_quarantine(self):
        # Una voce di una versione vecchia, promossa: al riavvio torna in
        # quarantena con la versione nuova.
        self.store.tools.register(dict(weave_manifest(), version="0.6.0"))
        self.store.tools.set_class(WEAVE_TOOL, "project-pack", "prova")
        again = Store(self.store.path)
        try:
            row = next(row for row in again.tools.status() if row["name"] == WEAVE_TOOL)
        finally:
            again.close()
        self.assertEqual(row["version"], WEAVE_VERSION)
        self.assertEqual(row["toolClass"], "quarantine")

    def test_an_empty_seed_list_changes_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "hub.sqlite3")
            try:
                names = {row["name"] for row in ToolCatalog(store.contracts, seeds=()).status()}
            finally:
                store.close()
        self.assertEqual(names, {record.name for record in builtin_records()})

    def _old_promoted_weave(self) -> ToolCatalog:
        """Archivio con `weave` 0.6.0 promosso e un catalogo nuovo che porta la 0.7.1."""
        self.store.tools.register(dict(weave_manifest(), version="0.6.0"))
        self.store.tools.set_class(WEAVE_TOOL, "project-pack", "prova")
        return ToolCatalog(self.store.contracts, seeds=(weave_record(),))

    @staticmethod
    def _weave_row(catalog) -> dict:
        return next(row for row in catalog.status() if row["name"] == WEAVE_TOOL)

    def test_a_concurrent_reader_waits_for_the_seeding(self):
        # Due richieste insieme dopo un aggiornamento: chi arriva per secondo non
        # deve leggere la voce vecchia promossa mentre l'altra la sta riseminando.
        catalog = self._old_promoted_weave()
        contracts = self.store.contracts
        original_save = contracts.save
        started = threading.Event()
        release = threading.Event()

        def slow_save(*args, **kwargs):
            started.set()
            release.wait(10)
            return original_save(*args, **kwargs)

        rows: dict = {}

        def read(key):
            rows[key] = self._weave_row(catalog)

        with mock.patch.object(contracts, "save", side_effect=slow_save):
            first = threading.Thread(target=read, args=("first",))
            first.start()
            self.assertTrue(started.wait(10))
            second = threading.Thread(target=read, args=("second",))
            second.start()
            second.join(0.5)
            self.assertTrue(second.is_alive(), "il secondo lettore non ha aspettato la semina")
            release.set()
            first.join(10)
            second.join(10)
        for key in ("first", "second"):
            with self.subTest(reader=key):
                self.assertEqual(rows[key]["version"], WEAVE_VERSION)
                self.assertEqual(rows[key]["toolClass"], "quarantine")

    def test_a_failed_seeding_is_tried_again(self):
        catalog = self._old_promoted_weave()
        contracts = self.store.contracts
        original_save = contracts.save
        calls = []

        def flaky_save(*args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise sqlite3.OperationalError("database is locked")
            return original_save(*args, **kwargs)

        with mock.patch.object(contracts, "save", side_effect=flaky_save):
            with self.assertRaises(sqlite3.OperationalError):
                catalog.status()
            row = self._weave_row(catalog)
        self.assertEqual(row["version"], WEAVE_VERSION)
        self.assertEqual(row["toolClass"], "quarantine")


if __name__ == "__main__":
    unittest.main()
