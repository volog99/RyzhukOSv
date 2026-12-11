"""Migrazioni numerate del database, su `PRAGMA user_version` (spec 2.5, criterio 5).

Niente librerie: ogni migrazione ha un numero, un passo avanti (`su`) e uno
indietro (`giu`). Ogni passo gira in una transazione sua insieme al nuovo
numero di versione, cosi' un passo fallito non lascia mezzi cambi. Un database
scritto da una versione piu' nuova del codice non si migra: si apre in sola
lettura (`allinea`).

Una migrazione `facoltativa` (pulizia, non schema) non blocca l'avvio se fallisce:
il database resta alla versione di prima e il passo si riprova all'avvio dopo.
`dopo` gira fuori dalla transazione, solo quando il passo e' appena riuscito.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Callable, Optional, Tuple

LOG = logging.getLogger(__name__)


class ErroreMigrazione(Exception):
    """Una richiesta di migrazione fuori dall'intervallo conosciuto."""


class VersioneTroppoNuova(ErroreMigrazione):
    """Il database e' stato scritto da una versione piu' nuova del codice."""


@dataclass(frozen=True)
class Migrazione:
    numero: int
    nome: str
    su: Callable[[sqlite3.Connection], None]
    giu: Callable[[sqlite3.Connection], None]
    facoltativa: bool = False
    dopo: Optional[Callable[[sqlite3.Connection], None]] = None


def _nucleo_su(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS projects_runs ("
        " id TEXT PRIMARY KEY,"
        " work_order_id TEXT NOT NULL UNIQUE,"
        " nome TEXT NOT NULL DEFAULT '',"
        " spec TEXT NOT NULL DEFAULT '',"
        " piano TEXT NOT NULL DEFAULT '',"
        " stato TEXT NOT NULL DEFAULT 'attivo',"
        " created_at TEXT NOT NULL DEFAULT '',"
        " updated_at TEXT NOT NULL DEFAULT '')"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS stage_runs ("
        " id TEXT PRIMARY KEY,"
        " project_run_id TEXT NOT NULL DEFAULT '',"
        " work_order_id TEXT NOT NULL,"
        " passo TEXT NOT NULL,"
        " stato TEXT NOT NULL DEFAULT 'attivo',"
        " branch TEXT NOT NULL DEFAULT '',"
        " pr INTEGER NOT NULL DEFAULT 0,"
        " spec TEXT NOT NULL DEFAULT '',"
        " contatori TEXT NOT NULL DEFAULT '{}',"
        " created_at TEXT NOT NULL DEFAULT '',"
        " updated_at TEXT NOT NULL DEFAULT '')"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_stage_runs_ordine ON stage_runs (work_order_id, passo)"
    )


def _nucleo_giu(conn: sqlite3.Connection) -> None:
    conn.execute("DROP INDEX IF EXISTS idx_stage_runs_ordine")
    conn.execute("DROP TABLE IF EXISTS stage_runs")
    conn.execute("DROP TABLE IF EXISTS projects_runs")


def _ha_colonna(conn: sqlite3.Connection, tabella: str, colonna: str) -> bool:
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tabella,)
    ).fetchone():
        return False
    return any(riga[1] == colonna for riga in conn.execute("PRAGMA table_info(%s)" % tabella))


def _svuota_segreti_ganci(conn: sqlite3.Connection) -> None:
    """Svuota `event_hooks.secret` (ganci tolti in G1, decisione 18.1).

    Solo quella colonna: niente DROP, nessuna riga tolta. Con `secure_delete` la
    cella vecchia si azzera mentre si riscrive, cosi' il testo non resta nello
    spazio libero delle pagine. Nessun valore finisce in log o messaggi.
    """
    if not _ha_colonna(conn, "event_hooks", "secret"):
        return
    prima = int(conn.execute("PRAGMA secure_delete").fetchone()[0])
    conn.execute("PRAGMA secure_delete = ON")
    try:
        conn.execute("UPDATE event_hooks SET secret = '' WHERE secret IS NOT NULL AND secret <> ''")
    finally:
        conn.execute("PRAGMA secure_delete = %d" % prima)


def _ganci_su(conn: sqlite3.Connection) -> None:
    _svuota_segreti_ganci(conn)


def _ganci_giu(_conn: sqlite3.Connection) -> None:
    """Niente da rimettere: un segreto svuotato non si ricostruisce."""


def _travasa_wal(conn: sqlite3.Connection) -> None:
    """Porta le pagine nuove nel database e tronca il WAL: fra le pagine vecchie del
    file principale e i frame vecchi del WAL non resta il testo di prima."""
    esito = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    if esito and int(esito[0]) != 0:
        LOG.warning("travaso del WAL rimandato: il database e' occupato, finira' al prossimo")


MIGRAZIONI: Tuple[Migrazione, ...] = (
    Migrazione(1, "nucleo del motore: progetti e passi", _nucleo_su, _nucleo_giu),
    Migrazione(
        2,
        "segreti dei vecchi ganci svuotati",
        _ganci_su,
        _ganci_giu,
        facoltativa=True,
        dopo=_travasa_wal,
    ),
)
ULTIMA = MIGRAZIONI[-1].numero


def versione(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _passo(conn: sqlite3.Connection, azione: Callable, numero: int) -> None:
    if conn.in_transaction:
        conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        azione(conn)
        conn.execute("PRAGMA user_version = %d" % int(numero))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def migra(
    conn: sqlite3.Connection, verso: int, migrazioni: Tuple[Migrazione, ...] = MIGRAZIONI
) -> int:
    """Porta il database alla versione `verso`, un passo per transazione."""
    ultima = migrazioni[-1].numero if migrazioni else 0
    attuale = versione(conn)
    if attuale > ultima:
        raise VersioneTroppoNuova(
            "il database ha la versione %d, il codice arriva alla %d" % (attuale, ultima)
        )
    if not 0 <= int(verso) <= ultima:
        raise ErroreMigrazione("versione %s fuori dall'intervallo 0-%d" % (verso, ultima))
    per_numero = {m.numero: m for m in migrazioni}
    while attuale < verso:
        attuale += 1
        _passo(conn, per_numero[attuale].su, attuale)
    while attuale > verso:
        _passo(conn, per_numero[attuale].giu, attuale - 1)
        attuale -= 1
    return attuale


def allinea(conn: sqlite3.Connection) -> bool:
    """Porta il database all'ultima versione; vero se resta in sola lettura."""
    if versione(conn) > ULTIMA:
        if conn.in_transaction:
            conn.commit()
        conn.execute("PRAGMA query_only = ON")
        return True
    per_numero = {m.numero: m for m in MIGRAZIONI}
    attuale = versione(conn)
    while attuale < ULTIMA:
        passo = per_numero[attuale + 1]
        try:
            migra(conn, passo.numero)
        except Exception:
            if not passo.facoltativa:
                raise
            # Niente testo dell'errore: potrebbe riportare dati della riga.
            LOG.warning(
                "migrazione %d (%s) non riuscita: il database resta alla versione %d,"
                " si riprova al prossimo avvio",
                passo.numero,
                passo.nome,
                attuale,
            )
            return False
        attuale = passo.numero
        if passo.dopo is not None:
            try:
                passo.dopo(conn)
            except Exception:
                LOG.warning("migrazione %d: rifinitura non riuscita", passo.numero)
    return False
