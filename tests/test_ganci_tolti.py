"""G1: i ganci in uscita (webhook degli eventi) sono stati tolti, decisione del 10/12/2026."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.store import Store
from tests.test_ryzhuk_os import ServerCase


class TestGanciTolti(ServerCase):
    def test_rotta_dei_ganci_non_esiste(self):
        status, _body = self.call("GET", "/api/events/hooks")
        self.assertEqual(status, 404)
        status, _body = self.call("DELETE", "/api/events/hooks/abc123")
        self.assertEqual(status, 404)


class TestGanciTabellaEModulo(unittest.TestCase):
    def test_db_nuovo_senza_tabella_event_hooks(self):
        path = Path(tempfile.mkdtemp()) / "nuovo.sqlite3"
        Store(path)
        con = sqlite3.connect(str(path))
        try:
            nomi = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            con.close()
        self.assertNotIn("event_hooks", nomi)

    def test_nessun_modulo_importa_events(self):
        pacchetto = Path(__file__).resolve().parent.parent / "ryzhuk_os"
        self.assertFalse((pacchetto / "events.py").exists())
        for f in pacchetto.rglob("*.py"):
            testo = f.read_text(encoding="utf-8")
            self.assertNotIn("ryzhuk_os.events", testo, f.name)
            self.assertNotIn("events.dispatch", testo, f.name)
            self.assertNotRegex(testo, r"from \. import [^\n]*\bevents\b", f.name)
