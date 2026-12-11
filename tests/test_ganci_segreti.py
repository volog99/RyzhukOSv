"""Segreti dei vecchi ganci (decisione 18.1): la colonna `event_hooks.secret` si svuota
una volta sola all'avvio, senza lasciare il testo nei file del database.

La pulizia sta fuori dalla catena delle migrazioni di schema (`user_version`), con un
marcatore suo: un suo guasto non ferma mai le migrazioni.

Solo database finti in una cartella temporanea, con segreti finti.
"""

import logging
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ryzhuk_os import migrazioni, pulizie
from ryzhuk_os.store import Store

SEGRETO = "zefiro-quokka-mandolino-girasole-tamburo-ventaglio"
SEGRETO_2 = "pinguino-clessidra-lampone-astrolabio-fagotto"
CREDENZIALE = "credenziale-finta-di-prova-mai-vera"
NOME = "segreti-ganci"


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


def marcatore(percorso: Path):
    """Lo stato del marcatore della pulizia, o None se manca (anche senza tabella)."""
    conn = sqlite3.connect(str(percorso))
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='pulizie'"
        ).fetchone():
            return None
        riga = conn.execute("SELECT stato FROM pulizie WHERE nome = ?", (NOME,)).fetchone()
        return riga[0] if riga else None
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


def guasto(conn):
    raise sqlite3.OperationalError("guasto finto con " + SEGRETO)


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
        self.assertEqual(marcatore(self.percorso), "travasata")
        self.assertEqual(leggi(self.percorso, "PRAGMA user_version")[0][0], migrazioni.ULTIMA)

    def test_credenziali_intatte(self):
        store = Store(self.percorso)
        cred = store.add_credential("custom", "prova", CREDENZIALE)
        store.close()
        conn = sqlite3.connect(str(self.percorso))
        # Come un database di prima della pulizia: senza marcatore, con i ganci.
        conn.execute("DROP TABLE pulizie")
        conn.execute(
            "CREATE TABLE event_hooks (id TEXT PRIMARY KEY, event TEXT NOT NULL,"
            " url TEXT NOT NULL, secret TEXT DEFAULT '', created_at REAL NOT NULL)"
        )
        conn.execute(
            "INSERT INTO event_hooks VALUES ('g1', 'e', 'http://esempio.invalid', ?, 1.0)",
            (SEGRETO,),
        )
        conn.commit()
        conn.close()
        store = self.apri()
        self.assertEqual(store.credential_secret(cred["id"]), CREDENZIALE)
        self.assertEqual(leggi(self.percorso, "SELECT secret FROM event_hooks"), [("",)])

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
        # il marcatore dice che la pulizia e' gia' fatta.
        conn = sqlite3.connect(str(self.percorso))
        conn.execute("UPDATE event_hooks SET secret = 'dopo' WHERE id = 'g1'")
        conn.commit()
        conn.close()
        self.apri()
        self.assertEqual(leggi(self.percorso, "SELECT secret FROM event_hooks"), [("dopo",)])
        self.assertEqual(marcatore(self.percorso), "travasata")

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
        self.assertEqual(marcatore(self.percorso), "travasata")

    def test_base_senza_tabella(self):
        self.apri()
        nomi = {r[0] for r in leggi(self.percorso, "SELECT name FROM sqlite_master")}
        self.assertNotIn("event_hooks", nomi)
        self.assertEqual(marcatore(self.percorso), "travasata")

    def test_base_senza_colonna(self):
        crea_vecchio(self.percorso, colonna_segreto=False)
        self.apri()
        self.assertEqual(
            leggi(self.percorso, "SELECT id, url FROM event_hooks"),
            [("g1", "http://esempio.invalid")],
        )
        self.assertEqual(marcatore(self.percorso), "travasata")

    def test_base_da_versione_zero(self):
        crea_vecchio(self.percorso, versione=0)
        self.apri()
        self.assertEqual(leggi(self.percorso, "SELECT secret FROM event_hooks"), [("",)])
        self.assertEqual(resti(byte_dei_file(self.percorso)), [])

    def test_guasto_non_blocca_ne_ferma_le_migrazioni_e_non_segna(self):
        crea_vecchio(self.percorso, versione=0)
        with mock.patch.object(pulizie, "_svuota_segreti_ganci", guasto):
            with self.assertLogs("ryzhuk_os.pulizie", level=logging.WARNING):
                store = self.apri()
        self.assertFalse(store.sola_lettura)
        # Le migrazioni di schema vanno avanti comunque: la pulizia non e' nella catena.
        self.assertEqual(leggi(self.percorso, "PRAGMA user_version")[0][0], migrazioni.ULTIMA)
        self.assertIsNone(marcatore(self.percorso))
        self.assertEqual(leggi(self.percorso, "SELECT secret FROM event_hooks"), [(SEGRETO,)])
        store.close()
        # All'avvio dopo, senza guasto, la pulizia si fa.
        self.apri()
        self.assertEqual(leggi(self.percorso, "SELECT secret FROM event_hooks"), [("",)])
        self.assertEqual(marcatore(self.percorso), "travasata")

    def test_nessun_segreto_nei_log_quando_si_guasta(self):
        crea_vecchio(self.percorso)
        with mock.patch.object(pulizie, "_svuota_segreti_ganci", guasto):
            with self.assertLogs(level=logging.DEBUG) as log:
                self.apri()
        testo = "\n".join(log.output)
        self.assertIn("ryzhuk_os.pulizie", testo)  # il percorso del guasto e' passato davvero
        self.assertNotIn(SEGRETO, testo)
        self.assertNotIn("OperationalError", testo)

    def test_travaso_rimandato_si_riprova_all_avvio_dopo(self):
        crea_vecchio(self.percorso)
        with mock.patch.object(pulizie, "_travasa_wal", return_value=False):
            store = self.apri()
        self.assertEqual(leggi(self.percorso, "SELECT secret FROM event_hooks"), [("",)])
        self.assertEqual(marcatore(self.percorso), "svuotata")
        store.close()
        self.apri()
        self.assertEqual(marcatore(self.percorso), "travasata")

    def test_archivio_scritto_da_versione_nuova_resta_in_sola_lettura(self):
        crea_vecchio(self.percorso, versione=99)
        store = self.apri()
        self.assertTrue(store.sola_lettura)
        self.assertEqual(leggi(self.percorso, "PRAGMA user_version")[0][0], 99)
        self.assertIsNone(marcatore(self.percorso))


class SegretiGanciConnessioneTest(unittest.TestCase):
    """La pulizia da sola, su una connessione: sola lettura e marcatore atomico."""

    def setUp(self):
        self.cartella = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.cartella, ignore_errors=True)
        self.percorso = self.cartella / "vecchio.sqlite3"

    def test_connessione_in_sola_lettura_non_si_rompe(self):
        crea_vecchio(self.percorso)
        conn = sqlite3.connect("file:%s?mode=ro" % self.percorso.as_posix(), uri=True)
        self.addCleanup(conn.close)
        with self.assertLogs("ryzhuk_os.pulizie", level=logging.WARNING) as log:
            pulizie.esegui(conn)
        self.assertNotIn(SEGRETO, "\n".join(log.output))
        self.assertIsNone(marcatore(self.percorso))
        self.assertEqual(leggi(self.percorso, "SELECT secret FROM event_hooks"), [(SEGRETO,)])

    def test_marcatore_e_update_nella_stessa_transazione(self):
        crea_vecchio(self.percorso)
        conn = sqlite3.connect(str(self.percorso))
        self.addCleanup(conn.close)

        def aggiorna_poi_rompi(conn):
            conn.execute("UPDATE event_hooks SET secret = ''")
            raise sqlite3.OperationalError("guasto finto")

        with mock.patch.object(pulizie, "_svuota_segreti_ganci", aggiorna_poi_rompi):
            with self.assertLogs("ryzhuk_os.pulizie", level=logging.WARNING):
                pulizie.esegui(conn)
        self.assertIsNone(marcatore(self.percorso))
        self.assertEqual(conn.execute("SELECT secret FROM event_hooks").fetchall(), [(SEGRETO,)])

    def test_migrazioni_di_schema_senza_pulizie(self):
        nomi = [m.nome for m in migrazioni.MIGRAZIONI]
        self.assertFalse(any("ganci" in nome for nome in nomi))


if __name__ == "__main__":
    unittest.main()
