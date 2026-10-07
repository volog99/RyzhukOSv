"""Il proxy puro verso il Ryzhuk Assistant Service (T-014/AS-2).

Nessuna logica dell'assistente qui (ADR-077): si verifica solo che il modulo
inoltri con le intestazioni giuste, degradi (mai un errore bloccante, D7)
quando il servizio non risponde o manca il token, e che lo stream SSE arrivi
riga per riga senza bufferizzare l'intero flusso."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ryzhuk_os import assistant_proxy


def _write_owner_token(directory: Path, value: str) -> None:
    """Scrive owner.token nello stesso formato che `owner_token()` si aspetta
    sulla piattaforma corrente: DPAPI su Windows (come accade davvero), testo
    in chiaro altrove. Senza questo, su Windows `owner_token()` prova sempre
    a decifrare con DPAPI (assistant_proxy.py, ramo win32) e un fixture in
    chiaro fallisce con `AssistantNotConfigured`, anche quando il test non
    ha nulla a che fare con DPAPI."""
    path = directory / assistant_proxy.TOKEN_FILENAME
    if sys.platform == "win32":
        path.write_bytes(assistant_proxy._encrypt_dpapi(value))
    else:
        path.write_text(value, encoding="utf-8")


class _FakeAssistant(BaseHTTPRequestHandler):
    """Un finto Ryzhuk Assistant Service: registra cosa riceve, risponde a comando."""

    protocol_version = "HTTP/1.1"
    received: list[dict] = []
    sse_lines: list[bytes] = [
        b"retry: 2000\n",
        b"\n",
        b'data: {"kind": "ping"}\n',
        b"\n",
    ]
    status_for_events = 200

    def log_message(self, *_args) -> None:
        pass

    def _record(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        type(self).received.append(
            {
                "method": self.command,
                "path": self.path,
                "headers": dict(self.headers.items()),
                "body": body,
            }
        )
        return body

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/v1/assistant/events":
            self._record()
            self.send_response(type(self).status_for_events)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for line in type(self).sse_lines:
                self.wfile.write(line)
                self.wfile.flush()
            # Una SSE vera non finisce mai da sola: qui si chiude apposta la
            # connessione dopo la raffica di prova, cosi' il client smette di
            # leggere invece di restare in attesa di altri byte.
            self.close_connection = True
            return
        self._respond_json({"state": "online"})

    def do_POST(self) -> None:  # noqa: N802
        self._respond_json({"ok": True})

    def do_PATCH(self) -> None:  # noqa: N802
        self._respond_json({"ok": True})

    def do_DELETE(self) -> None:  # noqa: N802
        self._respond_json({"ok": True})

    def _respond_json(self, payload: dict) -> None:
        self._record()
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


_ENV_KEYS = ("RYZHUK_ASSISTANT_DATA", "RYZHUK_ASSISTANT_PORT", "LOCALAPPDATA")


class TestAssistantProxy(unittest.TestCase):
    def setUp(self) -> None:
        _FakeAssistant.received = []
        _FakeAssistant.sse_lines = [
            b"retry: 2000\n",
            b"\n",
            b'data: {"kind": "ping"}\n',
            b"\n",
        ]
        _FakeAssistant.status_for_events = 200

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _FakeAssistant)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

        self.data_dir = Path(tempfile.mkdtemp())
        _write_owner_token(self.data_dir, "segreto-di-prova")

        self._env_backup = {key: os.environ.get(key) for key in _ENV_KEYS}
        os.environ["RYZHUK_ASSISTANT_DATA"] = str(self.data_dir)
        os.environ["RYZHUK_ASSISTANT_PORT"] = str(self.port)
        os.environ.pop("LOCALAPPDATA", None)

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        for key, value in self._env_backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    # -- inoltro (non in streaming) -----------------------------------

    def test_forward_adds_bearer_token_and_origin_headers(self):
        status, _headers, content = assistant_proxy.forward("GET", "status")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(content), {"state": "online"})
        received = _FakeAssistant.received[-1]
        self.assertEqual(received["method"], "GET")
        self.assertEqual(received["path"], "/v1/assistant/status")
        self.assertEqual(
            received["headers"]["Authorization"], "Bearer segreto-di-prova"
        )
        self.assertEqual(received["headers"]["X-Ryzhuk-Origin-Type"], "owner_command")
        self.assertEqual(
            received["headers"]["X-Ryzhuk-Origin-Channel"], "ryzhuk_os_panel_token"
        )

    def test_forward_sends_the_body_on_post(self):
        assistant_proxy.forward("POST", "start", payload=b'{"reason": "test"}')
        received = _FakeAssistant.received[-1]
        self.assertEqual(received["body"], b'{"reason": "test"}')
        self.assertEqual(received["headers"]["Content-Type"], "application/json")

    def test_forward_reaches_a_nested_sub_path(self):
        assistant_proxy.forward("PATCH", "config")
        received = _FakeAssistant.received[-1]
        self.assertEqual(received["path"], "/v1/assistant/config")

    def test_forward_raises_offline_when_the_service_does_not_answer(self):
        closed = ThreadingHTTPServer(("127.0.0.1", 0), _FakeAssistant)
        closed_port = closed.server_address[1]
        closed.server_close()  # la porta resta libera: nessuno ci risponde piu'
        os.environ["RYZHUK_ASSISTANT_PORT"] = str(closed_port)
        with self.assertRaises(assistant_proxy.AssistantOffline):
            assistant_proxy.forward("GET", "status")

    def test_forward_raises_not_configured_without_a_token_file(self):
        empty_dir = Path(tempfile.mkdtemp())
        os.environ["RYZHUK_ASSISTANT_DATA"] = str(empty_dir)
        with self.assertRaises(assistant_proxy.AssistantNotConfigured):
            assistant_proxy.forward("GET", "status")

    def test_forward_raises_not_configured_without_any_data_dir(self):
        os.environ.pop("RYZHUK_ASSISTANT_DATA", None)
        os.environ.pop("LOCALAPPDATA", None)
        with self.assertRaises(assistant_proxy.AssistantNotConfigured):
            assistant_proxy.forward("GET", "status")

    @unittest.skipIf(
        sys.platform == "win32",
        "verifica il ramo non-DPAPI di owner_token() (lettura diretta del file "
        "in chiaro): su Windows quel ramo non e' mai raggiunto (assistant_proxy.py "
        "prova sempre CryptUnprotectData), quindi qui non c'e' nulla da verificare",
    )
    def test_owner_token_reads_the_plain_file_outside_windows(self):
        self.assertEqual(assistant_proxy.owner_token(), "segreto-di-prova")

    # -- flusso SSE -----------------------------------------------------

    def test_event_stream_forwards_lines_one_by_one(self):
        stream = assistant_proxy.open_event_stream()
        lines = list(stream.lines())
        self.assertIn(b"retry: 2000\n", lines)
        self.assertIn(b"\n", lines)
        self.assertTrue(any(b'"kind": "ping"' in line for line in lines))

    def test_event_stream_raises_offline_on_a_non_200_status(self):
        _FakeAssistant.status_for_events = 503
        with self.assertRaises(assistant_proxy.AssistantOffline):
            assistant_proxy.open_event_stream()

    def test_event_stream_raises_not_configured_without_a_token(self):
        os.environ.pop("RYZHUK_ASSISTANT_DATA", None)
        os.environ.pop("LOCALAPPDATA", None)
        with self.assertRaises(assistant_proxy.AssistantNotConfigured):
            assistant_proxy.open_event_stream()

    # -- validazione del percorso (path traversal, revisione del Director) --

    def test_forward_blocks_the_reported_traversal_without_contacting_the_service(self):
        with self.assertRaises(assistant_proxy.InvalidPath):
            assistant_proxy.forward("GET", "../../secret-escape")
        # Il servizio finto non deve aver ricevuto NULLA: la validazione
        # avviene prima di aprire qualunque connessione.
        self.assertEqual(_FakeAssistant.received, [])

    def test_event_stream_blocks_traversal_before_opening_any_connection(self):
        with self.assertRaises(assistant_proxy.InvalidPath):
            assistant_proxy.open_event_stream("../../secret-escape")
        self.assertEqual(_FakeAssistant.received, [])


class TestSubPathValidation(unittest.TestCase):
    """Solo la funzione pura, nessun servizio finto necessario."""

    def test_base_url_always_starts_with_the_prefix(self):
        url = assistant_proxy._base_url("status")
        self.assertTrue(url.split("127.0.0.1:8802", 1)[1].startswith("/v1/assistant/"))

    def test_ordinary_segments_are_accepted(self):
        for sub_path in ("status", "a/b/c", "config", "policy/evaluate", "resume"):
            with self.subTest(sub_path=sub_path):
                url = assistant_proxy._base_url(sub_path)
                self.assertIn(f"/v1/assistant/{sub_path}", url)

    def test_node_ids_with_a_colon_are_accepted(self):
        # T-015/AS-3: gli id del grafo unificato sono "tipo:id" (model:llama3,
        # tool:shell.run, os:ryzhuk_os): senza questo, GET/POST /nodes/{id} dal
        # tab Neural Core fallirebbe sempre con InvalidPath.
        for sub_path in (
            "nodes/model:llama3",
            "nodes/tool:shell.run",
            "nodes/os:ryzhuk_os",
            "nodes/os:ryzhuk_os/actions/test",
        ):
            with self.subTest(sub_path=sub_path):
                url = assistant_proxy._base_url(sub_path)
                self.assertIn(f"/v1/assistant/{sub_path}", url)

    def test_dot_segments_are_rejected(self):
        for sub_path in ("..", ".", "a/../b", "a/./b", "../../secret-escape", "a/.."):
            with self.subTest(sub_path=sub_path):
                with self.assertRaises(assistant_proxy.InvalidPath):
                    assistant_proxy._validate_sub_path(sub_path)

    def test_separator_variants_are_rejected(self):
        for sub_path in ("a//b", "a\\b", "http://evil", "a\\..\\b"):
            with self.subTest(sub_path=sub_path):
                with self.assertRaises(assistant_proxy.InvalidPath):
                    assistant_proxy._validate_sub_path(sub_path)

    def test_percent_encoded_separators_are_rejected_case_insensitively(self):
        for sub_path in (
            "a%2eb",
            "a%2Eb",
            "a%2fb",
            "a%2Fb",
            "a%5cb",
            "a%5Cb",
            "..%2f..%2fsecret",
        ):
            with self.subTest(sub_path=sub_path):
                with self.assertRaises(assistant_proxy.InvalidPath):
                    assistant_proxy._validate_sub_path(sub_path)

    def test_control_characters_are_rejected(self):
        for sub_path in ("a\x00b", "a\tb", "a\nb", "a\rb"):
            with self.subTest(sub_path=sub_path):
                with self.assertRaises(assistant_proxy.InvalidPath):
                    assistant_proxy._validate_sub_path(sub_path)

    def test_empty_path_is_rejected(self):
        for sub_path in ("", "/", "///"):
            with self.subTest(sub_path=sub_path):
                with self.assertRaises(assistant_proxy.InvalidPath):
                    assistant_proxy._validate_sub_path(sub_path)

    def test_spaces_and_other_odd_characters_are_rejected(self):
        for sub_path in ("a b", "a?b", "a#b", "a<b", "a>b", "a|b", 'a"b'):
            with self.subTest(sub_path=sub_path):
                with self.assertRaises(assistant_proxy.InvalidPath):
                    assistant_proxy._validate_sub_path(sub_path)

    def test_leading_and_trailing_slashes_are_tolerated(self):
        self.assertEqual(assistant_proxy._validate_sub_path("/status/"), "status")
        self.assertEqual(assistant_proxy._validate_sub_path("status"), "status")


if __name__ == "__main__":
    unittest.main()
