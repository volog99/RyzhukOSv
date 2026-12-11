"""Pulizie una tantum dei dati, fuori dalla catena delle migrazioni di schema.

Le migrazioni (`migrazioni.py`, su `PRAGMA user_version`) cambiano lo schema e
fermano l'avvio se falliscono. Una pulizia invece non deve mai fermare nulla:
ha un marcatore suo nella tabella `pulizie`, scritto nella stessa transazione
del lavoro, e se si guasta resta da fare e si riprova all'avvio dopo. Cosi' le
migrazioni di schema non dipendono mai da una pulizia.

Stati del marcatore: `svuotata` (dati puliti), `travasata` (anche il WAL e'
stato riportato nel file e troncato). Un travaso rimandato si riprova.

Nessun valore dei dati finisce in log o messaggi: solo il nome della pulizia.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from typing import Callable, Optional, Tuple

LOG = logging.getLogger(__name__)

SVUOTATA = "svuotata"
TRAVASATA = "travasata"


def _ha_tabella(conn: sqlite3.Connection, tabella: str) -> bool:
    riga = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tabella,)
    ).fetchone()
    return bool(riga)


def _ha_colonna(conn: sqlite3.Connection, tabella: str, colonna: str) -> bool:
    if not _ha_tabella(conn, tabella):
        return False
    return any(riga[1] == colonna for riga in conn.execute("PRAGMA table_info(%s)" % tabella))


def _svuota_segreti_ganci(conn: sqlite3.Connection) -> None:
    """Svuota `event_hooks.secret` (ganci tolti in G1, decisione 18.1).

    Solo quella colonna: niente DROP, nessuna riga tolta. Con `secure_delete` la
    cella vecchia si azzera mentre si riscrive, cosi' il testo non resta nello
    spazio libero delle pagine. Limite: i segreti di ganci cancellati prima (senza
    `secure_delete`) possono restare nelle pagine libere; li toglierebbe solo un
    VACUUM, che non si fa senza una decisione.
    """
    if not _ha_colonna(conn, "event_hooks", "secret"):
        return
    prima = int(conn.execute("PRAGMA secure_delete").fetchone()[0])
    conn.execute("PRAGMA secure_delete = ON")
    try:
        conn.execute("UPDATE event_hooks SET secret = '' WHERE secret IS NOT NULL AND secret <> ''")
    finally:
        conn.execute("PRAGMA secure_delete = %d" % prima)


def _segreti_ganci(conn: sqlite3.Connection) -> None:
    _svuota_segreti_ganci(conn)


def _travasa_wal(conn: sqlite3.Connection) -> bool:
    """Porta le pagine nuove nel file e tronca il WAL: fra le pagine vecchie del
    file principale e i frame vecchi del WAL non resta il testo di prima. Falso se
    il database e' occupato (si riprova all'avvio dopo)."""
    esito = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    return not (esito and int(esito[0]) != 0)


PULIZIE: Tuple[Tuple[str, Callable[[sqlite3.Connection], None]], ...] = (
    ("segreti-ganci", _segreti_ganci),
)


def _stato(conn: sqlite3.Connection, nome: str) -> Optional[str]:
    if not _ha_tabella(conn, "pulizie"):
        return None
    riga = conn.execute("SELECT stato FROM pulizie WHERE nome = ?", (nome,)).fetchone()
    return str(riga[0]) if riga else None


def _pulisci(conn: sqlite3.Connection, nome: str, lavoro: Callable) -> None:
    """Lavoro e marcatore in una transazione sola: o tutti e due o nessuno."""
    if conn.in_transaction:
        conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS pulizie ("
            " nome TEXT PRIMARY KEY, stato TEXT NOT NULL, at REAL NOT NULL)"
        )
        lavoro(conn)
        conn.execute(
            "INSERT OR REPLACE INTO pulizie (nome, stato, at) VALUES (?, ?, ?)",
            (nome, SVUOTATA, time.time()),
        )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def _segna_travaso(conn: sqlite3.Connection, nome: str) -> None:
    if not _travasa_wal(conn):
        LOG.warning("pulizia %s: travaso del WAL rimandato, si riprova al prossimo avvio", nome)
        return
    conn.execute(
        "UPDATE pulizie SET stato = ?, at = ? WHERE nome = ?", (TRAVASATA, time.time(), nome)
    )
    conn.commit()


def esegui(conn: sqlite3.Connection) -> None:
    """Fa le pulizie non ancora fatte. Non solleva mai: un guasto resta da rifare."""
    for nome, lavoro in PULIZIE:
        try:
            stato = _stato(conn, nome)
            if stato is None:
                _pulisci(conn, nome, lavoro)
                stato = SVUOTATA
            if stato == SVUOTATA:
                _segna_travaso(conn, nome)
        except Exception:
            # Niente testo dell'errore: potrebbe riportare dati della riga.
            LOG.warning("pulizia %s non riuscita: si riprova al prossimo avvio", nome)
