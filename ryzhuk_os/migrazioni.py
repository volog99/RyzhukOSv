"""Migrazioni numerate del database, su `PRAGMA user_version` (spec 2.5, criterio 5).

Niente librerie: ogni migrazione ha un numero, un passo avanti (`su`) e uno
indietro (`giu`). Ogni passo gira in una transazione sua insieme al nuovo
numero di versione, cosi' un passo fallito non lascia mezzi cambi. Un database
scritto da una versione piu' nuova del codice non si migra: si apre in sola
lettura (`allinea`).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Callable, Tuple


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


MIGRAZIONI: Tuple[Migrazione, ...] = (
    Migrazione(1, "nucleo del motore: progetti e passi", _nucleo_su, _nucleo_giu),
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
    migra(conn, ULTIMA)
    return False
