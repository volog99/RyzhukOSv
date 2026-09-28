"""Le 4 rotte `/api/assistant/v1/<resto>` viste dall'HTTP reale (T-014/AS-2).

`test_assistant_proxy.py` verifica il modulo puro (`assistant_proxy.py`)
isolato; questo file verifica che `server.py` le colleghi correttamente:
solo il proprietario (`is_admin()`), il degrado a 503 quando il servizio
Assistant non risponde o non e' configurato, e l'inoltro SSE di
`/api/assistant/v1/events` (token in query, come `/events`).
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

from ryzhuk_os import assistant_proxy  # noqa: E402

_ENV_KEYS = ("RYZHUK_ASSISTANT_DATA", "RYZHUK_ASSISTANT_PORT", "LOCALAPPDATA")

# Stessi due nodi di `/v1/assistant/graph` sotto, indicizzati per id: usati
# anche da `/v1/assistant/nodes/<id>` (T-015/AS-3, tab Neural Core) cosi' il
# pannello dei dettagli vede lo stesso oggetto che il grafo gia' mostra,
# invece della risposta generica di stato.
_GRAPH_NODES = {
    "assistant_core": {
        "id": "assistant_core",
        "type": "assistant_core",
        "label": "Ryzhuk Assistant",
        "owner": "assistant",
        "status": "online",
        "mock": False,
    },
    "os:ryzhuk_os": {
        "id": "os:ryzhuk_os",
        "type": "ryzhuk_os",
        "label": "Ryzhuk OS",
        "owner": "ryzhuk_os",
        "status": "online",
        "mock": False,
    },
}


class _FakeAssistantService(BaseHTTPRequestHandler):
    """Un finto Ryzhuk Assistant Service: registra le intestazioni ricevute."""

    protocol_version = "HTTP/1.1"
    received: list[dict] = []

    # T-018a3: risposta configurabile per /models/route e /context/build - un
    # test la sovrascrive (e la ripristina in addCleanup) per simulare 200
    # (source=ryzhuk_os o local_fallback), 202 (require_approval), 409
    # (nessun modello idoneo) o 503 (Ryzhuk OS irraggiungibile), senza un
    # secondo finto servizio. Il default e' un instradamento riuscito.
    route_response: tuple[int, dict] = (
        200,
        {
            "decision": {"decision": "allow", "reason": "ok"},
            "result": {
                "selected_model": "local-coder-7b",
                "fallback_model": "local-coder-3b",
                "reason": "primario del ruolo coder",
                "source": "ryzhuk_os",
                "confidence": 0.92,
                "expected_cost": "0.004",
            },
        },
    )
    context_response: tuple[int, dict] = (
        200,
        {
            "decision": {"decision": "allow", "reason": "ok"},
            "result": {
                "run": {
                    "system_context": "Ryzhuk OS Context Builder v1",
                    "task_context": "Task: prova",
                    "relevant_files": [{"path": "ryzhuk_os/server.py", "line": 12}],
                    "relevant_memories": [{"id": "m1", "text": "ricordo di prova"}],
                    "tool_set": ["fs.read", "shell.run"],
                    "constraints": ["niente segreti nel contesto"],
                    "excluded_context": [
                        {
                            "item": "tool: extra",
                            "reason": "budget token esaurito (priorita' tool_set)",
                        }
                    ],
                    "token_budget": {"max": 4000, "used_estimate": 1234},
                },
            },
        },
    )

    def log_message(self, *_args) -> None:
        pass

    def _record_and_reply(self, payload: dict, status: int = 200) -> None:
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
        out = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/v1/assistant/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.write(b'data: {"kind": "ping"}\n\n')
            self.close_connection = True
            return
        if self.path == "/v1/assistant/graph/events":
            # T-015/AS-3: stesso schema esatto di /v1/assistant/events qui
            # sopra, sotto-percorso diverso.
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.write(
                b'event: rz.assistant.graph.node_changed\ndata: {"node_id": "tool:shell.run"}\n\n'
            )
            self.close_connection = True
            return
        if self.path == "/v1/assistant/graph":
            self._record_and_reply(
                {
                    "nodes": list(_GRAPH_NODES.values()),
                    "edges": [
                        {
                            "id": "e1",
                            "type": "observes",
                            "source": "assistant_core",
                            "target": "os:ryzhuk_os",
                            "mock": False,
                        },
                    ],
                }
            )
            return
        if self.path.startswith("/v1/assistant/nodes/"):
            # T-015/AS-3: stesso oggetto gia' visto in /graph, non lo stato
            # generico qui sotto - il pannello dei dettagli del tab Neural
            # Core legge tipo/owner/stato del nodo, non un `autonomy_mode`.
            node_id = self.path[len("/v1/assistant/nodes/") :]
            self._record_and_reply(_GRAPH_NODES.get(node_id, {"error": "not_found"}))
            return
        self._record_and_reply({"state": "online", "autonomy_mode": "supervised"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/v1/assistant/models/route":
            status, payload = type(self).route_response
            self._record_and_reply(payload, status)
            return
        if self.path == "/v1/assistant/context/build":
            status, payload = type(self).context_response
            self._record_and_reply(payload, status)
            return
        self._record_and_reply({"ok": True})

    def do_PATCH(self) -> None:  # noqa: N802
        self._record_and_reply({"ok": True})


class TestAssistantProxyRoutes(ServerCase):
    """Boots il server reale di Ryzhuk OS; l'Assistant e' un finto servizio."""

    def setUp(self):
        self._env_backup = {key: os.environ.get(key) for key in _ENV_KEYS}
        os.environ.pop("RYZHUK_ASSISTANT_DATA", None)
        os.environ.pop("RYZHUK_ASSISTANT_PORT", None)
        os.environ.pop("LOCALAPPDATA", None)
        _FakeAssistantService.received = []
        self.server_module._ensure_admin()

    def tearDown(self):
        for key, value in self._env_backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _configure_owner_token(self, value: str = "segreto-di-prova") -> Path:
        # DPAPI su Windows, testo in chiaro altrove: lo stesso formato che
        # `owner_token()` si aspetta davvero sulla piattaforma corrente
        # (assistant_proxy.py prova sempre CryptUnprotectData su win32, quindi
        # un fixture in chiaro fallirebbe con AssistantNotConfigured li').
        data_dir = Path(tempfile.mkdtemp())
        token_path = data_dir / "owner.token"
        if sys.platform == "win32":
            token_path.write_bytes(assistant_proxy._encrypt_dpapi(value))
        else:
            token_path.write_text(value, encoding="utf-8")
        os.environ["RYZHUK_ASSISTANT_DATA"] = str(data_dir)
        return data_dir

    def _start_fake_assistant(self) -> int:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _FakeAssistantService)
        httpd.daemon_threads = True
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        # addCleanup esegue in ordine LIFO: server_close() va registrato PRIMA
        # cosi' shutdown() (registrato dopo) gira per primo. Nell'ordine
        # opposto (bug osservato su Windows) server_close() chiude il socket
        # mentre il thread serve_forever() e' ancora dentro il suo select(),
        # e select() su un socket gia' chiuso solleva OSError WinError 10038 -
        # rumore che su Linux passa inosservato ma su Windows sporca l'output.
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        os.environ["RYZHUK_ASSISTANT_PORT"] = str(port)
        return port

    # -- accesso --------------------------------------------------------

    def test_only_the_owner_can_use_the_proxy(self):
        self._configure_owner_token()
        self._start_fake_assistant()
        status, body = self.call(
            "POST",
            "/api/users",
            {"username": "operatore_assistente", "password": "pw", "role": "operator"},
        )
        self.assertEqual(status, 200)
        status, body = self.call(
            "POST",
            "/api/login",
            {"username": "operatore_assistente", "password": "pw"},
            token=False,
        )
        self.assertEqual(status, 200)
        session = body["token"]
        status, body = self.call("GET", "/api/assistant/v1/status", token=session)
        self.assertEqual(status, 403)

    def test_the_owner_reaches_the_assistant_status(self):
        self._configure_owner_token()
        self._start_fake_assistant()
        status, body = self.call("GET", "/api/assistant/v1/status")
        self.assertEqual(status, 200)
        self.assertEqual(body["state"], "online")
        received = _FakeAssistantService.received[-1]
        self.assertEqual(received["path"], "/v1/assistant/status")
        self.assertEqual(received["headers"]["Authorization"], "Bearer segreto-di-prova")
        self.assertEqual(received["headers"]["X-Ryzhuk-Origin-Type"], "owner_command")
        self.assertEqual(received["headers"]["X-Ryzhuk-Origin-Channel"], "ryzhuk_os_panel_token")

    def test_a_patch_body_reaches_the_assistant(self):
        self._configure_owner_token()
        self._start_fake_assistant()
        status, body = self.call(
            "PATCH", "/api/assistant/v1/config", {"autonomy_mode": "safe_mode"}
        )
        self.assertEqual(status, 200)
        received = _FakeAssistantService.received[-1]
        self.assertEqual(received["path"], "/v1/assistant/config")
        self.assertEqual(json.loads(received["body"]), {"autonomy_mode": "safe_mode"})

    # -- validazione del percorso (path traversal, revisione del Director) --

    def test_path_traversal_is_rejected_before_reaching_the_service(self):
        self._configure_owner_token()
        self._start_fake_assistant()
        status, body = self.call("GET", "/api/assistant/v1/../../secret-escape")
        self.assertEqual(status, 400)
        self.assertEqual(body, {"error": "invalid_path"})
        # Il finto servizio non deve aver visto NULLA: niente contatto di rete
        # quando il percorso e' gia' respinto localmente.
        self.assertEqual(_FakeAssistantService.received, [])

    def test_percent_encoded_traversal_is_also_rejected(self):
        self._configure_owner_token()
        self._start_fake_assistant()
        status, body = self.call("GET", "/api/assistant/v1/..%2f..%2fsecret-escape")
        self.assertEqual(status, 400)
        self.assertEqual(body, {"error": "invalid_path"})
        self.assertEqual(_FakeAssistantService.received, [])

    # -- degrado (D7) -----------------------------------------------------

    def test_offline_service_degrades_to_503_not_an_error(self):
        self._configure_owner_token()
        closed = ThreadingHTTPServer(("127.0.0.1", 0), _FakeAssistantService)
        closed_port = closed.server_address[1]
        closed.server_close()
        os.environ["RYZHUK_ASSISTANT_PORT"] = str(closed_port)
        status, body = self.call("GET", "/api/assistant/v1/status")
        self.assertEqual(status, 503)
        self.assertEqual(body["state"], "assistant_offline")

    def test_missing_token_degrades_to_503_not_configured(self):
        self._start_fake_assistant()  # il servizio risponde: il problema e' solo il token
        status, body = self.call("GET", "/api/assistant/v1/status")
        self.assertEqual(status, 503)
        self.assertEqual(body["state"], "assistant_not_configured")

    # -- SSE --------------------------------------------------------------

    def test_events_are_forwarded_line_by_line(self):
        self._configure_owner_token()
        self._start_fake_assistant()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", f"/api/assistant/v1/events?token={self.server_module.TOKEN}")
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertIn("text/event-stream", response.getheader("Content-Type", ""))
            body = response.read()
        finally:
            conn.close()
        self.assertIn(b"retry: 2000", body)
        self.assertIn(b'"kind": "ping"', body)

    def test_events_reject_a_wrong_token(self):
        self._configure_owner_token()
        self._start_fake_assistant()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", "/api/assistant/v1/events?token=sbagliato")
            response = conn.getresponse()
            self.assertEqual(response.status, 403)
            response.read()
        finally:
            conn.close()

    # -- Neural Core (T-015/AS-3): grafo e SSE dedicata ---------------------

    def test_the_graph_is_forwarded_with_both_sides_nodes(self):
        self._configure_owner_token()
        self._start_fake_assistant()
        status, body = self.call("GET", "/api/assistant/v1/graph")
        self.assertEqual(status, 200)
        node_ids = {n["id"] for n in body["nodes"]}
        self.assertIn("assistant_core", node_ids)
        self.assertIn("os:ryzhuk_os", node_ids)

    def test_graph_events_are_forwarded_line_by_line(self):
        # Senza il caso apposito in server.py, questa richiesta passerebbe
        # dalla rotta generica (bufferizzata) e non tornerebbe mai per un
        # flusso SSE infinito: qui il finto servizio chiude subito, quindi il
        # test da solo non lo dimostra, ma verifica che il contenuto arrivi
        # davvero in streaming (Content-Type corretto, righe intatte).
        self._configure_owner_token()
        self._start_fake_assistant()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", f"/api/assistant/v1/graph/events?token={self.server_module.TOKEN}")
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertIn("text/event-stream", response.getheader("Content-Type", ""))
            body = response.read()
        finally:
            conn.close()
        self.assertIn(b"retry: 2000", body)
        self.assertIn(b"event: rz.assistant.graph.node_changed", body)
        self.assertIn(b'"node_id": "tool:shell.run"', body)

    def test_graph_events_reject_a_wrong_token(self):
        self._configure_owner_token()
        self._start_fake_assistant()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", "/api/assistant/v1/graph/events?token=sbagliato")
            response = conn.getresponse()
            self.assertEqual(response.status, 403)
            response.read()
        finally:
            conn.close()

    def test_graph_events_degrade_to_503_when_the_assistant_is_off(self):
        self._configure_owner_token()
        closed = ThreadingHTTPServer(("127.0.0.1", 0), _FakeAssistantService)
        closed_port = closed.server_address[1]
        closed.server_close()
        os.environ["RYZHUK_ASSISTANT_PORT"] = str(closed_port)
        status, body = self.call(
            "GET", f"/api/assistant/v1/graph/events?token={self.server_module.TOKEN}"
        )
        self.assertEqual(status, 503)
        self.assertEqual(body["state"], "assistant_offline")


if __name__ == "__main__":
    import unittest

    unittest.main()
