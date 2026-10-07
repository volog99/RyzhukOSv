"""Il salvataggio locale dei dati: copia coerente, chiave insieme al registro."""

import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.backup_locale import LEGGIMI, copia_database, nome_cartella, salva


def dati_finti(radice: Path) -> Path:
    """Una cartella dati in miniatura, con un database vero in WAL."""
    dati = radice / "data"
    dati.mkdir()
    db = sqlite3.connect(dati / "hub.sqlite3")
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE agenti (id TEXT PRIMARY KEY, nome TEXT)")
        db.execute("INSERT INTO agenti VALUES ('a1', 'anna')")
        db.commit()
    finally:
        db.close()
    (dati / "registro.key").write_text("chiave", encoding="utf-8")
    (dati / "registro.log").write_text("riga\n", encoding="utf-8")
    (dati / "token.txt").write_text("token", encoding="utf-8")
    (dati / "allegati").mkdir()
    (dati / "allegati" / "nota.txt").write_text("ciao", encoding="utf-8")
    return dati


class TestNomeCartella(unittest.TestCase):
    def test_the_name_is_a_sortable_utc_stamp(self):
        momento = datetime(2026, 9, 23, 14, 5, 6, tzinfo=timezone.utc)
        self.assertEqual(nome_cartella(momento), "20260923-140506")

    def test_two_days_apart_sort_in_order(self):
        primo = nome_cartella(datetime(2026, 9, 23, 9, 0, 0, tzinfo=timezone.utc))
        secondo = nome_cartella(datetime(2026, 9, 24, 8, 0, 0, tzinfo=timezone.utc))
        self.assertLess(primo, secondo)


class TestSalvataggio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.radice = Path(self.tmp.name)
        self.dati = dati_finti(self.radice)
        self.destinazione = self.radice / "salvataggio"

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_database_copy_is_complete_and_usable(self):
        salva(self.destinazione, self.dati)
        copia = self.destinazione / "hub.sqlite3"
        self.assertTrue(copia.exists())
        db = sqlite3.connect(copia)
        try:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(
                db.execute("SELECT nome FROM agenti").fetchone()[0], "anna"
            )
        finally:
            db.close()

    def test_the_copy_is_a_single_file_without_sidecars(self):
        """Un salvataggio si ripristina copiando un file, non tre."""
        salva(self.destinazione, self.dati)
        avanzi = list(self.destinazione.glob("hub.sqlite3-*"))
        self.assertEqual(avanzi, [], f"file di appoggio rimasti: {avanzi}")

    def test_the_ledger_key_goes_with_the_ledger(self):
        salva(self.destinazione, self.dati)
        self.assertTrue((self.destinazione / "registro.key").exists())
        self.assertTrue((self.destinazione / "registro.log").exists())

    def test_the_folders_and_the_readme_are_copied(self):
        salva(self.destinazione, self.dati)
        self.assertEqual(
            (self.destinazione / "allegati" / "nota.txt").read_text(encoding="utf-8"),
            "ciao",
        )
        self.assertEqual(
            (self.destinazione / "LEGGIMI.txt").read_text(encoding="utf-8"), LEGGIMI
        )

    def test_the_originals_are_left_alone(self):
        salva(self.destinazione, self.dati)
        self.assertTrue((self.dati / "hub.sqlite3").exists())
        self.assertTrue((self.dati / "registro.key").exists())

    def test_a_missing_file_is_not_a_crash(self):
        (self.dati / "token.txt").unlink()
        salva(self.destinazione, self.dati)
        self.assertFalse((self.destinazione / "token.txt").exists())
        self.assertTrue((self.destinazione / "hub.sqlite3").exists())

    def test_saving_twice_in_the_same_place_is_refused(self):
        salva(self.destinazione, self.dati)
        with self.assertRaises(FileExistsError):
            salva(self.destinazione, self.dati)

    def test_the_default_place_is_under_data(self):
        meta = salva(None, self.dati)
        self.assertEqual(meta.parent.name, "salvataggi")
        self.assertEqual(meta.parent.parent, self.dati)


class TestCopiaDatabase(unittest.TestCase):
    def test_an_unreadable_source_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(sqlite3.OperationalError):
                copia_database(
                    Path(tmp) / "non-esiste.sqlite3", Path(tmp) / "copia.sqlite3"
                )

    def test_a_file_that_is_not_a_database_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            finto = Path(tmp) / "finto.sqlite3"
            finto.write_text("non sono un database", encoding="utf-8")
            with self.assertRaises(sqlite3.DatabaseError):
                copia_database(finto, Path(tmp) / "copia.sqlite3")
