"""Claim con lease, epoch e fencing token nel database del Live Workspace (SPEC 003 §7).

Le funzioni lavorano dentro una transazione aperta da chi chiama (`weave_live`).
L'ora e' quella del server (il parametro `now`): l'orologio del client non conta.
Un claim scaduto o riassegnato non torna in vita con un battito: il vecchio
possessore resta fuori anche se ritorna in rete. I payload gia' depositati
restano (vivono nelle proposte, non nei claim).
"""

from __future__ import annotations

import sqlite3
import uuid

from .weave_claims import EDIT_EXCLUSIVE, MODES, modes_conflict
from .weave_live_fs import LiveError, normalize_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS claims (
  claim_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, resource TEXT NOT NULL,
  owner TEXT NOT NULL, mode TEXT NOT NULL, head_revision TEXT NOT NULL,
  lease_until REAL NOT NULL, epoch INTEGER NOT NULL, fencing_token INTEGER NOT NULL,
  task_id TEXT NOT NULL, state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fencing (project_id TEXT PRIMARY KEY, value INTEGER NOT NULL);
"""
ACTIVE = "active"


def _row(conn: sqlite3.Connection, claim_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM claims WHERE claim_id=?", (claim_id,)).fetchone()


def _fetch(conn: sqlite3.Connection, claim_id: str) -> dict:
    row = _row(conn, claim_id)
    if row is None:
        raise LiveError("CLAIM_EXPIRED", "Il claim non esiste piu'")
    return _public(row)


def _public(row: sqlite3.Row) -> dict:
    return {key: row[key] for key in row.keys()}


def resource_path(resource: str) -> str:
    """Il file di una risorsa (`percorso` o `percorso::simbolo`), gia' normalizzato."""
    head, _, symbol = str(resource).partition("::")
    clean = normalize_path(head)
    return clean + ("::" + symbol.strip() if symbol.strip() else "")


def expire_stale(conn: sqlite3.Connection, project_id: str, now: float) -> list[str]:
    rows = conn.execute(
        "SELECT claim_id FROM claims WHERE project_id=? AND state=? AND lease_until<=?",
        (project_id, ACTIVE, now),
    ).fetchall()
    ids = [r["claim_id"] for r in rows]
    for claim_id in ids:
        conn.execute("UPDATE claims SET state='expired' WHERE claim_id=?", (claim_id,))
    return ids


def _next_token(conn: sqlite3.Connection, project_id: str) -> int:
    conn.execute("INSERT OR IGNORE INTO fencing(project_id, value) VALUES (?, 0)", (project_id,))
    conn.execute("UPDATE fencing SET value=value+1 WHERE project_id=?", (project_id,))
    return conn.execute("SELECT value FROM fencing WHERE project_id=?", (project_id,)).fetchone()[0]


def _insert(conn, project_id, resource, owner, mode, head, ttl, now, task_id) -> dict:
    epoch = (
        conn.execute(
            "SELECT COALESCE(MAX(epoch), 0) FROM claims WHERE project_id=? AND resource=?",
            (project_id, resource),
        ).fetchone()[0]
        + 1
    )
    claim_id = "cl-" + uuid.uuid4().hex[:12]
    conn.execute(
        "INSERT INTO claims VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (claim_id, project_id, resource, owner, mode, head, now + ttl, epoch,
         _next_token(conn, project_id), task_id, ACTIVE),
    )  # fmt: skip
    return _fetch(conn, claim_id)


def grant(conn, project_id, resource, owner, mode, head, task_id, ttl, now) -> dict:
    if mode not in MODES:
        raise LiveError("POLICY_DENIED", "Modalita' del claim sconosciuta")
    resource = resource_path(resource)
    expire_stale(conn, project_id, now)
    active = conn.execute(
        "SELECT * FROM claims WHERE project_id=? AND state=?", (project_id, ACTIVE)
    ).fetchall()
    for other in active:  # rinnovo: stessa risorsa, stesso possessore e modo, stesso token
        if (other["resource"], other["owner"], other["mode"]) == (resource, owner, mode):
            conn.execute(
                "UPDATE claims SET lease_until=? WHERE claim_id=?", (now + ttl, other["claim_id"])
            )
            return _fetch(conn, other["claim_id"])
    for other in active:
        if overlaps(resource, other["resource"]) and modes_conflict(mode, other["mode"]):
            raise LiveError(
                "POLICY_DENIED",
                f"«{resource}» e' gia' in modifica esclusiva o cooperativa di {other['owner']}",
                retryable=True,
            )
    return _insert(conn, project_id, resource, owner, mode, head, ttl, now, task_id)


def heartbeat(conn, claim_id: str, owner: str, token: int, ttl: float, now: float) -> dict:
    """Allunga il lease solo se il claim e' ancora vivo, e' di chi lo chiede e il token e' quello giusto."""
    row = check(conn, claim_id, owner, token, now)
    conn.execute("UPDATE claims SET lease_until=? WHERE claim_id=?", (now + ttl, row["claim_id"]))
    return _fetch(conn, claim_id)


def check(conn, claim_id: str, owner: str, token: int, now: float) -> sqlite3.Row:
    """Il claim vale ancora? Altrimenti `CLAIM_EXPIRED` (scaduto) o `FENCING_REJECTED` (superato)."""
    row = _row(conn, claim_id)
    if row is None:
        raise LiveError("CLAIM_EXPIRED", "Il claim non esiste piu'")
    if row["state"] == "expired" or (row["state"] == ACTIVE and row["lease_until"] <= now):
        conn.execute("UPDATE claims SET state='expired' WHERE claim_id=?", (claim_id,))
        raise LiveError("CLAIM_EXPIRED", "Il lease del claim e' scaduto", retryable=True)
    if row["state"] != ACTIVE or row["owner"] != owner or row["fencing_token"] != token:
        raise LiveError(
            "FENCING_REJECTED", "Il claim e' stato riassegnato o rilasciato: token superato"
        )
    return row


def release(conn, claim_id: str, owner: str, token: int, now: float) -> dict:
    row = check(conn, claim_id, owner, token, now)
    conn.execute("UPDATE claims SET state='released' WHERE claim_id=?", (row["claim_id"],))
    return _fetch(conn, claim_id)


def reassign(conn, claim_id: str, new_owner: str, ttl: float, now: float) -> dict:
    """Nuovo possessore, epoch piu' alto e token nuovo: il vecchio token non promuove piu'."""
    row = _row(conn, claim_id)
    if row is None or row["state"] != ACTIVE or row["lease_until"] <= now:
        raise LiveError("CLAIM_EXPIRED", "Il claim non e' piu' attivo")
    conn.execute("UPDATE claims SET state='reassigned' WHERE claim_id=?", (claim_id,))
    return _insert(
        conn, row["project_id"], row["resource"], new_owner, row["mode"],
        row["head_revision"], ttl, now, row["task_id"],
    )  # fmt: skip


def overlaps(left: str, right: str) -> bool:
    """Due risorse si toccano: stesso file e (una delle due e' il file intero o stesso simbolo)."""
    left_file, _, left_symbol = left.partition("::")
    right_file, _, right_symbol = right.partition("::")
    return left_file == right_file and (
        not left_symbol or not right_symbol or left_symbol == right_symbol
    )


def foreign_exclusive(
    conn, project_id: str, path: str, owner: str, now: float, symbols: set[str] | None = None
) -> str:
    """Chi tiene un claim esclusivo vivo che tocca la modifica, diverso da `owner`, o vuoto.

    `symbols` sono le funzioni toccate in `path`; `None` vuol dire tutto il file. Un claim
    sul file intero blocca sempre; uno su `path::f` solo se la modifica tocca `f` (WS-01).
    """
    rows = conn.execute(
        "SELECT owner, resource FROM claims WHERE project_id=? AND state=? AND mode=? AND lease_until>?",
        (project_id, ACTIVE, EDIT_EXCLUSIVE, now),
    ).fetchall()
    for row in rows:
        held, _, symbol = row["resource"].partition("::")
        if row["owner"] == owner or held != path:
            continue
        if not symbol or symbols is None or symbol in symbols:
            return row["owner"]
    return ""


def listing(conn, project_id: str, now: float) -> list[dict]:
    expire_stale(conn, project_id, now)
    rows = conn.execute(
        "SELECT * FROM claims WHERE project_id=? ORDER BY fencing_token", (project_id,)
    )
    return [_public(r) for r in rows]
