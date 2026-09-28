"""Avvio del server: la porta si apre subito, l'indice del codice si costruisce in
sottofondo (collaudo sul PC del 28/09: con l'embedding vero l'avvio restava fermo)."""

import tempfile
import threading
import time
from pathlib import Path
from unittest import mock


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
        mock.patch.object(server, "ThreadingHTTPServer", return_value=fake_server),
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
