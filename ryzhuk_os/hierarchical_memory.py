"""Memoria gerarchica condivisa: ricordi che vivono a livelli diversi.

Dove la memoria per agente (`memory.py`) tiene appunti di un solo agente, qui i
ricordi appartengono a un *livello* e a un *ambito* dentro quel livello:

    personal    i miei appunti, visibili solo a me (o al proprietario)
    system      regole e vincoli globali: solo il proprietario li tocca
    project     cio' che vale per un progetto
    office      cio' che vale per un ufficio
    agent       cio' che vale per un singolo agente
    mission     cio' che vale dentro una missione
    temporary   appunti a scadenza, cancellati da soli

Ogni ricordo porta con se' chi lo ha scritto (provenienza), una revisione per
rilevare i conflitti (scrittura ottimistica) e, se temporaneo, una scadenza
(retention). La lettura e' filtrata da un ACL: il proprietario vede tutto, un
agente vede solo il suo livello, un utente vede progetto/ufficio ma non li
modifica.
"""

from __future__ import annotations

import sqlite3
import time
import uuid

LEVELS = ("personal", "system", "project", "office", "agent", "mission", "temporary")

OWNER_ROLES = ("admin", "owner")

_TEXT_LIMIT = 2000


def can_read(actor: dict, level: str, scope_id: str) -> bool:
    """Chi puo' leggere un ricordo in questo livello e ambito."""
    if actor.get("role") in OWNER_ROLES:
        return True
    if level in ("personal", "agent", "temporary"):
        return actor.get("id") == scope_id
    if level == "system":
        return False
    # project, office, mission: visibili a ogni utente autenticato
    return bool(actor.get("id"))


def can_write(actor: dict, level: str, scope_id: str) -> bool:
    """Chi puo' scrivere: il proprietario, oppure l'agente/utente nel proprio ambito."""
    if actor.get("role") in OWNER_ROLES:
        return True
    if level in ("agent", "personal", "temporary"):
        return actor.get("id") == scope_id
    return False


class AccessDenied(RuntimeError):
    """L'attore non puo' leggere o scrivere in questo livello/ambito."""


class Conflict(RuntimeError):
    """La revisione di base non corrisponde: qualcun altro ha gia' scritto."""


class HierarchicalMemory:
    """I ricordi condivisi, su una tabella tutta loro dentro lo stesso SQLite."""

    def __init__(self, db: sqlite3.Connection, lock) -> None:
        self._db = db
        self._lock = lock
        with self._lock:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS shared_memory ("
                " id TEXT PRIMARY KEY, level TEXT NOT NULL, scope_id TEXT NOT NULL,"
                " text TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'note',"
                " actor TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 0,"
                " created_at REAL NOT NULL, expires_at REAL)"
            )
            self._db.execute(
                "CREATE INDEX IF NOT EXISTS idx_shared_memory_scope"
                " ON shared_memory (level, scope_id, created_at)"
            )
            self._db.commit()

    def remember(
        self,
        level: str,
        scope_id: str,
        text: str,
        actor: dict,
        kind: str = "note",
        ttl: float | None = None,
    ) -> dict:
        """Scrive un ricordo, se l'attore ne ha il diritto. TTL solo temporaneo."""
        if level not in LEVELS:
            raise KeyError("livello sconosciuto: " + level)
        if not can_write(actor, level, scope_id):
            raise AccessDenied("scrittura negata su " + level + "/" + scope_id)
        text = (text or "").strip()[:_TEXT_LIMIT]
        if not text:
            return {}
        if level == "temporary" and ttl is None:
            ttl = 3600.0  # un'ora di default: la memoria temporanea scade
        if level != "temporary":
            ttl = None  # la retention vale solo per il temporaneo
        memory_id = uuid.uuid4().hex[:12]
        now = time.time()
        expires = now + ttl if ttl is not None else None
        with self._lock:
            self._db.execute(
                "INSERT INTO shared_memory"
                " (id, level, scope_id, text, kind, actor, revision, created_at, expires_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)",
                (memory_id, level, scope_id, text, kind, actor.get("id", ""), now, expires),
            )
            self._db.commit()
        return {
            "id": memory_id,
            "level": level,
            "scopeId": scope_id,
            "text": text,
            "kind": kind,
            "actor": actor.get("id", ""),
            "revision": 0,
            "expiresAt": expires,
        }

    def update(self, memory_id: str, text: str, actor: dict, base_revision: int) -> dict:
        """Aggiorna con controllo ottimistico: revisione di base o conflitto."""
        row = self._row("SELECT * FROM shared_memory WHERE id = ?", (memory_id,))
        if row is None:
            raise KeyError(memory_id)
        if not can_write(actor, row["level"], row["scope_id"]):
            raise AccessDenied("scrittura negata su " + row["level"] + "/" + row["scope_id"])
        if row["revision"] != base_revision:
            raise Conflict("revisione divergente: " + str(row["revision"]))
        text = (text or "").strip()[:_TEXT_LIMIT]
        with self._lock:
            self._db.execute(
                "UPDATE shared_memory SET text = ?, revision = revision + 1 WHERE id = ?",
                (text, memory_id),
            )
            self._db.commit()
        updated = self._row("SELECT * FROM shared_memory WHERE id = ?", (memory_id,))
        if updated is None:
            raise KeyError(memory_id)
        return self._public(updated)

    # -- lettura ---------------------------------------------------------

    def recall(
        self,
        actor: dict,
        level: str,
        scope_id: str,
        limit: int = 10,
    ) -> list[dict]:
        """I ricordi visibili all'attore in questo livello/ambito, piu' recenti prima."""
        if not can_read(actor, level, scope_id):
            raise AccessDenied("lettura negata su " + level + "/" + scope_id)
        self.purge_expired()
        rows = self._rows(
            "SELECT * FROM shared_memory WHERE level = ? AND scope_id = ?"
            " ORDER BY created_at DESC LIMIT ?",
            (level, scope_id, limit),
        )
        return [self._public(r) for r in rows]

    def purge_expired(self) -> int:
        """Cancella i ricordi temporanei scaduti. Ritorna quanti ne ha tolti."""
        with self._lock:
            cursor = self._db.execute(
                "DELETE FROM shared_memory WHERE expires_at IS NOT NULL AND expires_at <= ?",
                (time.time(),),
            )
            self._db.commit()
            return cursor.rowcount

    # -- interni ---------------------------------------------------------

    def _row(self, sql: str, args: tuple = ()) -> dict | None:
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        return dict(rows[0]) if rows else None

    def _rows(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    @staticmethod
    def _public(row: dict) -> dict:
        return {
            "id": row["id"],
            "level": row["level"],
            "scopeId": row["scope_id"],
            "text": row["text"],
            "kind": row["kind"],
            "actor": row["actor"],
            "revision": row["revision"],
            "expiresAt": row["expires_at"],
        }
