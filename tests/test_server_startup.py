"""Avvio del server: la porta si apre subito, l'indice del codice si costruisce in
sottofondo (collaudo sul PC del 28/09: con l'embedding vero l'avvio restava fermo)."""

import queue
import socket
import tempfile
import threading
import time
from http.client import HTTPConnection
from pathlib import Path
from unittest import TestCase, mock


def _server():
    """Il modulo del server su un archivio temporaneo, come `ServerCase`: importarlo
    a livello di modulo lo legava all'archivio vero `data/hub.sqlite3` anche per tutti
    gli altri test della stessa esecuzione (utenti e ricordi accumulati fra un'esecuzione
    e l'altra: 409 nei test dell'Adapter)."""
    from ryzhuk_os import store

    original = store.Store
    db_path = Path(tempfile.mkdtemp()) / "hub.sqlite3"

    class TempStore(original):
        def __init__(self, path=None):
            super().__init__(db_path)

    store.Store = TempStore
    try:
        from ryzhuk_os import server
    finally:
        store.Store = original
    return server


def test_main_does_not_wait_for_the_code_index():
    server = _server()
    release = threading.Event()
    started = threading.Event()

    def slow_index_sync(changes=None):
        started.set()
        release.wait(10)

    fake_server = mock.Mock()
    fake_server.server_address = ("127.0.0.1", 8801)
    fake_server.serve_forever.side_effect = KeyboardInterrupt
    with (
        mock.patch.object(server, "_ensure_admin"),
        mock.patch.object(server, "_migrate_local_model_profiles"),
        mock.patch.object(server, "_start_local_team"),
        mock.patch.object(server, "_index_sync", side_effect=slow_index_sync),
        mock.patch.object(server.WATCHER, "start"),
        mock.patch.object(server.SCHEDULER, "start"),
        mock.patch.object(server.TELEGRAM, "start"),
        mock.patch.object(server.COMPUTE_CONTROL, "start_watchdog"),
        mock.patch.object(server, "DashboardServer", return_value=fake_server),
    ):
        t0 = time.monotonic()
        server.main()
        elapsed = time.monotonic() - t0
    try:
        assert started.wait(5), "l'indice deve comunque partire"
        assert elapsed < 5, f"main() ha aspettato l'indice ({elapsed:.1f} s)"
        fake_server.serve_forever.assert_called_once()
    finally:
        release.set()


def test_ollama_default_url_avoids_localhost_ipv6_resolution():
    # Su Windows 'localhost' risolve prima a ::1 mentre Ollama ascolta su 127.0.0.1:
    # ogni connessione aspettava il fallimento IPv6.
    from ryzhuk_os import embeddings, local_team, providers

    assert local_team.DEFAULT_BASE_URL.startswith("http://127.0.0.1:")
    assert providers.DEFAULT_BASE["ollama"].startswith("http://127.0.0.1:")
    assert "localhost" not in embeddings.ollama_embedder.__defaults__[0]



class ServerLaunchTests(TestCase):
    def test_url_opens_the_real_panel_after_binding_the_selected_port(self):
        server = _server()
        results: queue.Queue = queue.Queue()
        listeners = []
        make_server = server.DashboardServer

        def bind(*args, **kwargs):
            listener = make_server(*args, **kwargs)
            listeners.append(listener)
            return listener

        def open_dashboard(url):
            try:
                connection = HTTPConnection("127.0.0.1", listeners[0].server_port, timeout=5)
                try:
                    connection.request("GET", "/")
                    response = connection.getresponse()
                    results.put((url, response.status, b"Ryzhuk OS" in response.read()))
                finally:
                    connection.close()
            except Exception as error:
                results.put(error)

        def launch():
            try:
                server.main(open_browser=True)
            except Exception as error:
                results.put(error)

        with (
            mock.patch.object(server, "PORT", 0),
            mock.patch.object(server, "DashboardServer", side_effect=bind),
            mock.patch.object(server, "_open_dashboard", side_effect=open_dashboard),
            mock.patch.object(server, "_ensure_admin"),
            mock.patch.object(server, "_migrate_local_model_profiles"),
            mock.patch.object(server, "_start_local_team"),
            mock.patch.object(server, "_index_sync"),
            mock.patch.object(server.WATCHER, "start"),
            mock.patch.object(server.SCHEDULER, "start"),
            mock.patch.object(server.TELEGRAM, "start"),
            mock.patch.object(server.COMPUTE_CONTROL, "start_watchdog"),
        ):
            worker = threading.Thread(target=launch, daemon=True)
            worker.start()
            try:
                result = results.get(timeout=7)
                if isinstance(result, Exception):
                    raise result
                self.assertEqual(result, (f"http://localhost:{listeners[0].server_port}", 200, True))
            finally:
                if listeners and worker.is_alive():
                    threading.Thread(target=listeners[0].shutdown, daemon=True).start()
                worker.join(timeout=3)
            self.assertFalse(worker.is_alive())

    def test_busy_port_does_not_open_browser_or_start_background_services(self):
        server = _server()
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            other.listen(1)
            port = other.getsockname()[1]
            with (
                mock.patch.object(server, "PORT", port),
                mock.patch.object(server, "_open_dashboard") as open_dashboard,
                mock.patch.object(server, "_start_local_team") as start_team,
            ):
                with self.assertRaisesRegex(SystemExit, f"127.0.0.1:{port}"):
                    server.main(open_browser=True)
                open_dashboard.assert_not_called()
                start_team.assert_not_called()


    def test_windows_uses_exclusive_address_before_binding(self):
        server = _server()
        listener = object.__new__(server.DashboardServer)
        listener.socket = mock.Mock()
        option = mock.sentinel.windows_exclusive

        def base_bind():
            self.assertFalse(listener.allow_reuse_address)
            self.assertFalse(listener.allow_reuse_port)
            listener.socket.setsockopt.assert_called_once_with(socket.SOL_SOCKET, option, 1)

        with (
            mock.patch.object(server.sys, "platform", "win32"),
            mock.patch.object(socket, "SO_EXCLUSIVEADDRUSE", option, create=True),
            mock.patch.object(server.ThreadingHTTPServer, "server_bind", side_effect=base_bind) as bind,
        ):
            listener.server_bind()
        bind.assert_called_once_with()

    def test_two_dashboard_listeners_cannot_share_the_same_port(self):
        server = _server()
        with server.DashboardServer(("127.0.0.1", 0), server.Handler) as first:
            with self.assertRaises(OSError):
                with server.DashboardServer(first.server_address, server.Handler):
                    pass
