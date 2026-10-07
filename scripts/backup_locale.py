"""Salvataggio locale dei dati di lavoro.

Copia in una cartella datata il database e i file che gli stanno intorno. Il
database si copia con l'API di backup di SQLite, non a mano: il file e' in WAL e
una copia del solo ``.sqlite3`` puo' perdere le transazioni ancora nel ``-wal``.

Niente di tutto questo finisce nel repository: i salvataggi vivono sotto
``data/``, che e' ignorato da git perche' contiene chiavi e conversazioni vere.
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
DATI = RADICE / "data"
SALVATAGGI = "salvataggi"

# Il registro senza la sua chiave non si verifica piu': vanno salvati insieme.
FILE_SINGOLI = ("hub.sqlite3", "registro.key", "registro.log", "token.txt")
CARTELLE = ("allegati", "dataset")

LEGGIMI = """Salvataggio locale dei dati di RyzhukOS.

Cosa c'e' qui dentro:
  hub.sqlite3   lo stato autorevole (conversazioni, agenti, contratti, tool,
                dogfooding, kill switch), copiato con l'API di backup di SQLite
  registro.key  la chiave del registro firmato: senza questa il registro non
                si puo' piu' verificare
  registro.log  il registro delle azioni
  token.txt     il token di accesso alla plancia
  allegati/     gli allegati delle conversazioni
  dataset/      i dataset di valutazione

Per ripristinare: ferma il server, copia hub.sqlite3 (e registro.key) dentro
data/, riavvia. Il resto e' opzionale.

Questi file contengono credenziali e dati reali: restano in locale e non vanno
mai aggiunti a git.
"""


def nome_cartella(adesso: datetime | None = None) -> str:
    """Il nome della cartella: data e ora UTC, ordinabile e senza sorprese."""
    momento = adesso or datetime.now(timezone.utc)
    return momento.strftime("%Y%m%d-%H%M%S")


def copia_database(origine: Path, destinazione: Path) -> int:
    """Copia il database e ne verifica l'integrita'. Torna la dimensione copiata.

    Le connessioni si chiudono a mano: ``with sqlite3.connect(...)`` fa commit,
    non chiude, e su Windows un file ancora aperto resta bloccato.
    """
    sorgente = sqlite3.connect(f"file:{origine}?mode=ro", uri=True)
    try:
        copia = sqlite3.connect(destinazione)
        try:
            sorgente.backup(copia)
            # Un salvataggio deve essere un file solo: uscendo dal WAL le
            # transazioni finiscono dentro il .sqlite3 e i file di appoggio
            # spariscono. Il programma li rimette al primo avvio.
            copia.execute("PRAGMA journal_mode=DELETE")
            esito = copia.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            copia.close()
    finally:
        sorgente.close()
    if esito != "ok":
        raise RuntimeError("copia del database non integra: " + str(esito))
    return destinazione.stat().st_size


def salva(destinazione: Path | None = None, dati: Path | None = None) -> Path:
    """Crea il salvataggio e restituisce la cartella. Non tocca gli originali."""
    cartella_dati = dati or DATI
    meta = destinazione or (cartella_dati / SALVATAGGI / nome_cartella())
    if meta.exists():
        raise FileExistsError("la cartella esiste gia': " + str(meta))
    meta.mkdir(parents=True)
    for nome in FILE_SINGOLI:
        origine = cartella_dati / nome
        if not origine.exists():
            continue
        if nome == "hub.sqlite3":
            copia_database(origine, meta / nome)
        else:
            shutil.copy2(origine, meta / nome)
    for nome in CARTELLE:
        origine = cartella_dati / nome
        if origine.is_dir():
            shutil.copytree(origine, meta / nome)
    (meta / "LEGGIMI.txt").write_text(LEGGIMI, encoding="utf-8")
    return meta


def main() -> int:
    parser = argparse.ArgumentParser(description="Salva i dati di lavoro in locale.")
    parser.add_argument(
        "--dove", default="", help="cartella di destinazione (opzionale)"
    )
    argomenti = parser.parse_args()
    meta = salva(Path(argomenti.dove) if argomenti.dove else None)
    peso = sum(item.stat().st_size for item in meta.rglob("*") if item.is_file())
    print(f"salvato in {meta}")
    print(f"peso: {peso / 1024:.1f} KB")
    for item in sorted(meta.iterdir()):
        print(("  [dir]  " if item.is_dir() else "  [file] ") + item.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
