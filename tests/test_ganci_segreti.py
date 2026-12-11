"""Segreti dei vecchi ganci (decisione 18.1): la colonna `event_hooks.secret` si svuota
una volta sola all'avvio, senza lasciare il testo nei file del database.

Solo database finti in una cartella temporanea, con segreti finti.
"""

import logging
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ryzhuk_os import migrazioni
from ryzhuk_os.store import Store

SEGRETO = "zefiro-quokka-mandolino-girasole-tamburo-ventaglio"
SEGRETO_2 = "pinguino-clessidra-lampone-astrolabio-fagotto"
VERSIONE_GANCI = 2


def crea_vecchio(percorso: Path, righe=None, versione: int = 1, colonna_segreto=True) -> None:
    """Un database vecchio con la tabella dei ganci (schema di prima di G1)."""
    righe = (
        righe
        if righe is not None
        else [("g1", "run.finished", "http://esempio.invalid/a", SEGRETO, 1.0)]
    )
    conn = sqlite3.connect(str(percorso))
    try:
        if colonna_segreto:
            conn.execute(
                "CREATE TABLE event_hooks (id TEXT PRIMARY KEY, event TEXT NOT NULL,"
                " url TEXT NOT NULL, secret TEXT DEFAULT '', created_at REAL NOT NULL)"
            )
            conn.executemany("INSERT INTO event_hooks VALUES (?, ?, ?, ?, ?)", righe)
        else:
            conn.execute(
                "CREATE TABLE event_hooks (id TEXT PRIMARY KEY, event TEXT NOT NULL,"
                " url TEXT NOT NULL, created_at REAL NOT NULL)"
            )
            conn.execute(
                "INSERT INTO event_hooks VALUES ('g1', 'e', 'http://esempio.invalid', 1.0)"
            )
        conn.execute("PRAGMA user_version = %d" % versione)
        conn.commit()
    finally:
        conn.close()


def leggi(percorso: Path, sql: str):
    conn = sqlite3.connect(str(percorso))
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def byte_dei_file(percorso: Path) -> bytes:
    """Il database e i suoi file di appoggio (WAL, journal), letti come byte."""
    dati = b""
    for nome in (percorso.name, percorso.name + "-wal", percorso.name + "-journal"):
        file = percorso.with_name(nome)
        if file.exists():
            dati += file.read_bytes()
    return dati


def resti(dati: bytes, segreto: str = SEGRETO, finestra: int = 8) -> list:
    """I pezzi del segreto (8 byte di fila) ancora leggibili: anche un avanzo parziale conta."""
    testo = segreto.encode()
    pezzi = {testo[i : i + finestra] for i in range(len(testo) - finestra + 1)}
    return sorted(pezzo for pezzo in pezzi if pezzo in dati)


class SegretiGanciTest(unittest.TestCase):
    def setUp(self):
        self.cartella = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.cartella, ignore_errors=True)
        self.percorso = self.cartella / "vecchio.sqlite3"

    def apri(self) -> Store:
        store = Store(self.percorso)
        self.addCleanup(store.close)
        return store

    def test_svuota_solo_la_colonna_e_tiene_righe_e_tabella(self):
        crea_vecchio(
            self.percorso,
            [
                ("g1", "run.finished", "http://esempio.invalid/a", SEGRETO, 1.0),
                ("g2", "run.failed", "http://esempio.invalid/b", SEGRETO_2, 2.0),
            ],
        )
        self.apri()
        righe = leggi(
            self.percorso, "SELECT id, event, url, secret, created_at FROM event_hooks ORDER BY id"
        )
        self.assertEqual(
            righe,
            [
                ("g1", "run.finished", "http://esempio.invalid/a", "", 1.0),
                ("g2", "run.failed", "http://esempio.invalid/b", "", 2.0),
            ],
        )
        self.assertEqual(leggi(self.percorso, "PRAGMA user_version")[0][0], migrazioni.ULTIMA)
        self.assertGreaterEqual(migrazioni.ULTIMA, VERSIONE_GANCI)

    def test_il_testo_non_resta_nei_byte_dei_file(self):
        # Piu' righe nella stessa pagina: con una sola riga SQLite riscrive la pagina
        # da capo e la prova passerebbe anche senza `secure_delete`.
        crea_vecchio(
            self.percorso,
            [
                ("g%d" % i, "run.finished", "http://esempio.invalid/%d" % i, SEGRETO + str(i), 1.0)
                for i in range(5)
            ],
        )
        self.assertTrue(resti(byte_dei_file(self.percorso)))
        store = self.apri()
        # A plancia aperta: database e WAL non hanno piu' il testo.
        self.assertEqual(resti(byte_dei_file(self.percorso)), [])
        store.close()
        self.assertEqual(resti(byte_dei_file(self.percorso)), [])

    def test_idempotente_e_una_volta_sola(self):
        crea_vecchio(self.percorso)
        self.apri().close()
        # Un gancio scritto dopo (per esempio da una copia vecchia) non si tocca piu':
        # il marcatore dice che la migrazione e' gia' fatta.
        conn = sqlite3.connect(str(self.percorso))
        conn.execute("UPDATE event_hooks SET secret = 'dopo' WHERE id = 'g1'")
        conn.commit()
        conn.close()
        self.apri()
        self.assertEqual(leggi(self.percorso, "SELECT secret FROM event_hooks"), [("dopo",)])
        self.assertEqual(leggi(self.percorso, "PRAGMA user_version")[0][0], migrazioni.ULTIMA)

    def test_valori_null_e_vuoti_non_rompono(self):
        crea_vecchio(
            self.percorso,
            [
                ("g1", "e", "http://esempio.invalid/a", None, 1.0),
                ("g2", "e", "http://esempio.invalid/b", "", 2.0),
                ("g3", "e", "http://esempio.invalid/c", SEGRETO, 3.0),
            ],
        )
        self.apri()
        righe = leggi(self.percorso, "SELECT id, secret FROM event_hooks ORDER BY id")
        self.assertEqual(righe, [("g1", None), ("g2", ""), ("g3", "")])

    def test_tabella_vuota(self):
        crea_vecchio(self.percorso, [])
        self.apri()
        self.assertEqual(leggi(self.percorso, "SELECT COUNT(*) FROM event_hooks")[0][0], 0)
        self.assertEqual(leggi(self.percorso, "PRAGMA user_version")[0][0], migrazioni.ULTIMA)

    def test_base_senza_tabella(self):
        self.apri()
        nomi = {r[0] for r in leggi(self.percorso, "SELECT name FROM sqlite_master")}
        self.assertNotIn("event_hooks", nomi)
        self.assertEqual(leggi(self.percorso, "PRAGMA user_version")[0][0], migrazioni.ULTIMA)

    def test_base_senza_colonna(self):
        crea_vecchio(self.percorso, colonna_segreto=False)
        self.apri()
        self.assertEqual(
            leggi(self.percorso, "SELECT id, url FROM event_hooks"),
            [("g1", "http://esempio.invalid")],
        )
        self.assertEqual(leggi(self.percorso, "PRAGMA user_version")[0][0], migrazioni.ULTIMA)

    def test_base_da_versione_zero(self):
        crea_vecchio(self.percorso, versione=0)
        self.apri()
        self.assertEqual(leggi(self.percorso, "SELECT secret FROM event_hooks"), [("",)])
        self.assertEqual(resti(byte_dei_file(self.percorso)), [])

    def test_errore_non_blocca_e_non_segna_il_marcatore(self):
        crea_vecchio(self.percorso)

        def rotta(conn):
            raise sqlite3.OperationalError("guasto finto con " + SEGRETO)

        with mock.patch.object(migrazioni, "_svuota_segreti_ganci", rotta):
            with self.assertLogs("ryzhuk_os.migrazioni", level=logging.WARNING) as log:
                store = self.apri()
        self.assertFalse(store.sola_lettura)
        self.assertEqual(leggi(self.percorso, "PRAGMA user_version")[0][0], VERSIONE_GANCI - 1)
        self.assertEqual(leggi(self.percorso, "SELECT secret FROM event_hooks"), [(SEGRETO,)])
        testo = "\n".join(log.output)
        self.assertNotIn(SEGRETO, testo)
        self.assertNotIn("OperationalError", testo)
        store.close()
        # All'avvio dopo, senza guasto, la migrazione si fa.
        self.apri()
        self.assertEqual(leggi(self.percorso, "SELECT secret FROM event_hooks"), [("",)])

    def test_nessun_segreto_nei_log_dell_avvio(self):
        crea_vecchio(self.percorso)
        with self.assertLogs(level=logging.DEBUG) as log:
            logging.getLogger("prova.segreti").debug("avvio")
            self.apri()
        self.assertNotIn(SEGRETO, "\n".join(log.output))

    def test_archivio_scritto_da_versione_nuova_resta_in_sola_lettura(self):
        crea_vecchio(self.percorso, versione=99)
        store = self.apri()
        self.assertTrue(store.sola_lettura)
        self.assertEqual(leggi(self.percorso, "PRAGMA user_version")[0][0], 99)


class SegretiGanciConnessioneTest(unittest.TestCase):
    """Il passo da solo, su una connessione: sola lettura e marcatore atomico."""

    def setUp(self):
        self.cartella = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.cartella, ignore_errors=True)
        self.percorso = self.cartella / "vecchio.sqlite3"

    def test_connessione_in_sola_lettura_non_si_rompe(self):
        crea_vecchio(self.percorso)
        conn = sqlite3.connect("file:%s?mode=ro" % self.percorso.as_posix(), uri=True)
        self.addCleanup(conn.close)
        with self.assertLogs("ryzhuk_os.migrazioni", level=logging.WARNING) as log:
            self.assertFalse(migrazioni.allinea(conn))
        self.assertEqual(migrazioni.versione(conn), VERSIONE_GANCI - 1)
        self.assertNotIn(SEGRETO, "\n".join(log.output))
        self.assertEqual(leggi(self.percorso, "SELECT secret FROM event_hooks"), [(SEGRETO,)])

    def test_marcatore_e_update_nella_stessa_transazione(self):
        crea_vecchio(self.percorso)
        conn = sqlite3.connect(str(self.percorso))
        self.addCleanup(conn.close)

        def aggiorna_poi_rompi(conn):
            conn.execute("UPDATE event_hooks SET secret = ''")
            raise sqlite3.OperationalError("guasto finto")

        with mock.patch.object(migrazioni, "_svuota_segreti_ganci", aggiorna_poi_rompi):
            with self.assertLogs("ryzhuk_os.migrazioni", level=logging.WARNING):
                migrazioni.allinea(conn)
        self.assertEqual(migrazioni.versione(conn), VERSIONE_GANCI - 1)
        self.assertEqual(conn.execute("SELECT secret FROM event_hooks").fetchall(), [(SEGRETO,)])

    def test_giu_non_rimette_nulla(self):
        crea_vecchio(self.percorso)
        conn = sqlite3.connect(str(self.percorso))
        self.addCleanup(conn.close)
        migrazioni.migra(conn, VERSIONE_GANCI)
        migrazioni.migra(conn, VERSIONE_GANCI - 1)
        self.assertEqual(conn.execute("SELECT secret FROM event_hooks").fetchall(), [("",)])


if __name__ == "__main__":
    unittest.main()
