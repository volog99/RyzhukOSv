"""MZ0b, criterio 5 (e 40): migrazioni numerate su `PRAGMA user_version`, senza librerie."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os import migrazioni
from ryzhuk_os.store import Store

RADICE = Path(__file__).resolve().parents[1]


def tabelle(conn: sqlite3.Connection) -> set:
    righe = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    return {riga[0] for riga in righe}


class MigrazioniTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)

    def test_migrazioni_su_giu_su(self):
        self.assertEqual(migrazioni.versione(self.conn), 0)
        for migrazione in migrazioni.MIGRAZIONI:
            with self.subTest(numero=migrazione.numero):
                prima = migrazione.numero - 1
                migrazioni.migra(self.conn, prima)
                self.assertEqual(migrazioni.versione(self.conn), prima)
                migrazioni.migra(self.conn, migrazione.numero)
                self.assertEqual(migrazioni.versione(self.conn), migrazione.numero)
                dopo_su = tabelle(self.conn)
                migrazioni.migra(self.conn, prima)
                self.assertEqual(migrazioni.versione(self.conn), prima)
                migrazioni.migra(self.conn, migrazione.numero)
                self.assertEqual(migrazioni.versione(self.conn), migrazione.numero)
                self.assertEqual(tabelle(self.conn), dopo_su)
        migrazioni.migra(self.conn, 0)
        self.assertEqual(migrazioni.versione(self.conn), 0)
        self.assertFalse({"projects_runs", "stage_runs"} & tabelle(self.conn))
        migrazioni.migra(self.conn, migrazioni.ULTIMA)
        self.assertEqual(migrazioni.versione(self.conn), migrazioni.ULTIMA)

    def test_numeri_consecutivi_con_su_e_giu(self):
        numeri = [m.numero for m in migrazioni.MIGRAZIONI]
        self.assertEqual(numeri, list(range(1, len(numeri) + 1)))
        self.assertEqual(migrazioni.ULTIMA, numeri[-1])
        for migrazione in migrazioni.MIGRAZIONI:
            self.assertTrue(callable(migrazione.su))
            self.assertTrue(callable(migrazione.giu))
            self.assertTrue(migrazione.nome.strip())

    def test_tabelle_del_nucleo(self):
        migrazioni.migra(self.conn, migrazioni.ULTIMA)
        self.assertTrue({"projects_runs", "stage_runs"} <= tabelle(self.conn))
        colonne = {riga[1] for riga in self.conn.execute("PRAGMA table_info(stage_runs)")}
        self.assertTrue(
            {"id", "project_run_id", "work_order_id", "passo", "stato", "branch", "pr", "spec"}
            <= colonne
        )

    def test_passo_fallito_non_lascia_mezzi_cambi(self):
        def rotta(conn):
            conn.execute("CREATE TABLE prova_mezza (id TEXT)")
            raise sqlite3.OperationalError("passo rotto")

        finte = migrazioni.MIGRAZIONI + (
            migrazioni.Migrazione(migrazioni.ULTIMA + 1, "rotta", rotta, lambda conn: None),
        )
        migrazioni.migra(self.conn, migrazioni.ULTIMA)
        with self.assertRaises(sqlite3.OperationalError):
            migrazioni.migra(self.conn, migrazioni.ULTIMA + 1, finte)
        self.assertEqual(migrazioni.versione(self.conn), migrazioni.ULTIMA)
        self.assertNotIn("prova_mezza", tabelle(self.conn))

    def test_versione_fuori_intervallo_rifiutata(self):
        for verso in (-1, migrazioni.ULTIMA + 1):
            with self.subTest(verso=verso):
                with self.assertRaises(migrazioni.ErroreMigrazione):
                    migrazioni.migra(self.conn, verso)
        self.assertEqual(migrazioni.versione(self.conn), 0)

    def test_dato_piu_nuovo_non_si_migra(self):
        self.conn.execute("PRAGMA user_version = %d" % (migrazioni.ULTIMA + 3))
        with self.assertRaises(migrazioni.VersioneTroppoNuova):
            migrazioni.migra(self.conn, migrazioni.ULTIMA)
        self.assertTrue(migrazioni.allinea(self.conn))
        with self.assertRaises(sqlite3.OperationalError):
            self.conn.execute("CREATE TABLE scrittura (id TEXT)")
        self.assertEqual(migrazioni.versione(self.conn), migrazioni.ULTIMA + 3)

    def test_allinea_porta_all_ultima(self):
        self.assertFalse(migrazioni.allinea(self.conn))
        self.assertEqual(migrazioni.versione(self.conn), migrazioni.ULTIMA)
        self.assertFalse(migrazioni.allinea(self.conn))
        self.assertEqual(migrazioni.versione(self.conn), migrazioni.ULTIMA)


class StoreMigrazioniTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "hub.sqlite3"

    def test_store_apre_e_migra(self):
        store = Store(self.path)
        try:
            self.assertFalse(store.sola_lettura)
        finally:
            store.close()
        conn = sqlite3.connect(str(self.path))
        try:
            self.assertEqual(migrazioni.versione(conn), migrazioni.ULTIMA)
            self.assertTrue({"projects_runs", "stage_runs"} <= tabelle(conn))
        finally:
            conn.close()

    def test_store_piu_nuovo_si_apre_in_sola_lettura(self):
        Store(self.path).close()
        conn = sqlite3.connect(str(self.path))
        conn.execute("PRAGMA user_version = %d" % (migrazioni.ULTIMA + 1))
        conn.commit()
        conn.close()
        store = Store(self.path)
        try:
            self.assertTrue(store.sola_lettura)
            self.assertEqual(store.contracts.list("work-order"), [])
            with self.assertRaises(sqlite3.OperationalError):
                store.workflow_store.enqueue("wo-1", 1, {})
        finally:
            store.close()


class NessunaLibreriaTest(unittest.TestCase):
    def test_nessuna_libreria_migrazioni_e_dspy(self):
        testo = (RADICE / "pyproject.toml").read_text(encoding="utf-8").lower()
        for nome in ("alembic", "sqlalchemy", "dspy"):
            self.assertNotIn(nome, testo)
        sorgente = (RADICE / "ryzhuk_os" / "migrazioni.py").read_text(encoding="utf-8")
        for nome in ("alembic", "sqlalchemy"):
            self.assertNotIn("import " + nome, sorgente)
        conn = sqlite3.connect(":memory:")
        try:
            migrazioni.migra(conn, 1)
            self.assertEqual(migrazioni.versione(conn), 1)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
