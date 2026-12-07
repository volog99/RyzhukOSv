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

RFC-009 SS3.1 (Advanced Memory Engine, T-018b1) aggiunge campi additivi -
`title`, `status`, `importance`/`confidence`, `sensitivity`, provenienza
tipizzata, `updated_at`/`last_used_at`, `links`, `audit_ref` - e tre
operazioni: `search` (ricerca libera, FTS5 se disponibile), `patch`
(modifica con concorrenza ottimistica e rispetto di `locked`) e `archive`
(cancellazione logica, mai fisica). Nessun campo esistente cambia nome o
sparisce: chi legge una riga vecchia riceve solo i nuovi campi ai default.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid

LEVELS = ("personal", "system", "project", "office", "agent", "mission", "temporary")

OWNER_ROLES = ("admin", "owner")

STATUSES = ("active", "deprecated", "archived", "locked")

SENSITIVITIES = ("public", "internal", "private", "secret")

_TEXT_LIMIT = 2000
_TITLE_LIMIT = 200

# Quanti candidati chiedere a FTS5/LIKE prima di filtrare per ACL e stato:
# abbastanza alto da non troncare risultati veri su una base di poche
# migliaia di righe, ma senza leggere mai l'intera tabella due volte.
_SEARCH_CANDIDATE_CAP = 5000

_UNSET = object()  # distingue "campo non toccato dal patch" da "impostato a None"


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


def _words(text: str) -> set[str]:
    """Le parole che contano: minuscole, niente punteggiatura, almeno 3 lettere."""
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2}


def _overlap_score(wanted: set[str], text: str, title: str) -> float:
    """Quota delle parole cercate che compaiono nel testo o nel titolo."""
    if not wanted:
        return 1.0
    found = _words(text) | _words(title)
    return len(wanted & found) / len(wanted)


class AccessDenied(RuntimeError):
    """L'attore non puo' leggere o scrivere in questo livello/ambito."""


class Conflict(RuntimeError):
    """La revisione di base non corrisponde: qualcun altro ha gia' scritto."""

    def __init__(self, current: dict):
        super().__init__("revisione divergente: " + str(current["revision"]))
        self.current = current


class Locked(RuntimeError):
    """Il ricordo e' `locked`: solo il proprietario puo' sbloccarlo, nient'altro."""


# Colonne additive di RFC-009 SS3.1: nome, dichiarazione SQL, retrocompatibili
# perche' ogni riga vecchia le riceve al valore di default della colonna.
_NEW_COLUMNS: tuple[tuple[str, str], ...] = (
    ("title", "TEXT NOT NULL DEFAULT ''"),
    ("status", "TEXT NOT NULL DEFAULT 'active'"),
    ("importance", "REAL"),
    ("confidence", "REAL"),
    ("sensitivity", "TEXT NOT NULL DEFAULT 'internal'"),
    ("source_kind", "TEXT NOT NULL DEFAULT ''"),
    ("source_ref", "TEXT NOT NULL DEFAULT ''"),
    ("updated_at", "REAL"),
    ("last_used_at", "REAL"),
    ("links", "TEXT NOT NULL DEFAULT '[]'"),
    ("audit_ref", "TEXT NOT NULL DEFAULT ''"),
)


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
        self._migrate()
        self._init_fts()

    def _migrate(self) -> None:
        """Aggiunge le colonne additive di RFC-009 SS3.1 se mancano ancora:
        un database con righe vecchie resta leggibile, ogni riga riceve i
        default della colonna, nessuna colonna esistente si tocca."""
        with self._lock:
            existing = {
                row[1]
                for row in self._db.execute(
                    "PRAGMA table_info(shared_memory)"
                ).fetchall()
            }
            for name, decl in _NEW_COLUMNS:
                if name not in existing:
                    self._db.execute(
                        f"ALTER TABLE shared_memory ADD COLUMN {name} {decl}"
                    )
            self._db.commit()

    def _init_fts(self) -> None:
        """La tabella FTS5 e' uno specchio (id, title, text): se il modulo
        FTS5 non e' compilato nel driver SQLite, la ricerca ripiega su LIKE
        parametrizzato in `search`, mai su una query non parametrizzata."""
        self._has_fts = True
        try:
            with self._lock:
                self._db.execute(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS shared_memory_fts"
                    " USING fts5(id UNINDEXED, title, text)"
                )
                self._db.commit()
        except sqlite3.OperationalError:
            self._has_fts = False

    def _fts_index(self, memory_id: str, title: str, text: str) -> None:
        if not self._has_fts:
            return
        with self._lock:
            self._db.execute("DELETE FROM shared_memory_fts WHERE id = ?", (memory_id,))
            self._db.execute(
                "INSERT INTO shared_memory_fts (id, title, text) VALUES (?, ?, ?)",
                (memory_id, title, text),
            )
            self._db.commit()

    def _fts_candidates(self, query: str, scope_id: str | None = None) -> list[str] | None:
        """Gli id che FTS5 considera pertinenti, piu' rilevanti prima; `None`
        se FTS5 non e' disponibile o la domanda non contiene parole utili -
        in quel caso `search` ripiega su LIKE."""
        if not self._has_fts:
            return None
        tokens = re.findall(r"\w+", query.lower())
        if not tokens:
            return None
        match_expr = " OR ".join(f'"{tok}"' for tok in tokens)
        try:
            with self._lock:
                sql = "SELECT shared_memory_fts.id FROM shared_memory_fts"
                args: tuple = (match_expr,)
                if scope_id is not None:
                    sql += " JOIN shared_memory ON shared_memory.id = shared_memory_fts.id"
                sql += " WHERE shared_memory_fts MATCH ?"
                if scope_id is not None:
                    sql += " AND shared_memory.scope_id = ?"
                    args += (scope_id,)
                rows = self._db.execute(
                    sql + " ORDER BY rank LIMIT ?", (*args, _SEARCH_CANDIDATE_CAP)
                ).fetchall()
            return [row[0] for row in rows]
        except sqlite3.OperationalError:
            return None

    @staticmethod
    def _validate_status(status: str) -> str:
        if status not in STATUSES:
            raise ValueError("stato sconosciuto: " + status)
        return status

    @staticmethod
    def _validate_sensitivity(sensitivity: str) -> str:
        if sensitivity not in SENSITIVITIES:
            raise ValueError("sensibilita' sconosciuta: " + sensitivity)
        return sensitivity

    @staticmethod
    def _validate_unit_interval(value, name: str) -> float | None:
        if value is None:
            return None
        number = float(value)
        if not 0.0 <= number <= 1.0:
            raise ValueError(name + " deve essere tra 0 e 1")
        return number

    def remember(
        self,
        level: str,
        scope_id: str,
        text: str,
        actor: dict,
        kind: str = "note",
        ttl: float | None = None,
        *,
        title: str = "",
        importance: float | None = None,
        confidence: float | None = None,
        sensitivity: str = "internal",
        status: str = "active",
        source_kind: str = "",
        source_ref: str = "",
        links: list | None = None,
        audit_ref: str = "",
    ) -> dict:
        """Scrive un ricordo, se l'attore ne ha il diritto. TTL solo temporaneo."""
        if level not in LEVELS:
            raise KeyError("livello sconosciuto: " + level)
        if not can_write(actor, level, scope_id):
            raise AccessDenied("scrittura negata su " + level + "/" + scope_id)
        text = (text or "").strip()[:_TEXT_LIMIT]
        if not text:
            return {}
        status = self._validate_status(status)
        sensitivity = self._validate_sensitivity(sensitivity)
        importance = self._validate_unit_interval(importance, "importance")
        confidence = self._validate_unit_interval(confidence, "confidence")
        if level == "temporary" and ttl is None:
            ttl = 3600.0  # un'ora di default: la memoria temporanea scade
        if level != "temporary":
            ttl = None  # la retention vale solo per il temporaneo
        memory_id = uuid.uuid4().hex[:12]
        now = time.time()
        expires = now + ttl if ttl is not None else None
        title = (title or "").strip()[:_TITLE_LIMIT]
        links_json = json.dumps(links or [])
        with self._lock:
            self._db.execute(
                "INSERT INTO shared_memory"
                " (id, level, scope_id, text, kind, actor, revision, created_at, expires_at,"
                " title, status, importance, confidence, sensitivity, source_kind, source_ref,"
                " updated_at, last_used_at, links, audit_ref)"
                " VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)",
                (
                    memory_id,
                    level,
                    scope_id,
                    text,
                    kind,
                    actor.get("id", ""),
                    now,
                    expires,
                    title,
                    status,
                    importance,
                    confidence,
                    sensitivity,
                    source_kind,
                    source_ref,
                    now,
                    links_json,
                    audit_ref,
                ),
            )
            self._db.commit()
        self._fts_index(memory_id, title, text)
        row = self._row("SELECT * FROM shared_memory WHERE id = ?", (memory_id,))
        assert row is not None  # appena inserita: non puo' mancare
        return self._public(row)

    def update(
        self, memory_id: str, text: str, actor: dict, base_revision: int
    ) -> dict:
        """Aggiorna solo il testo, con controllo ottimistico: revisione di
        base o conflitto. Firma invariata (nessun chiamante esistente si
        rompe); per il PATCH completo di RFC-009 SS3.1 vedi `patch`."""
        row = self._row("SELECT * FROM shared_memory WHERE id = ?", (memory_id,))
        if row is None:
            raise KeyError(memory_id)
        if not can_write(actor, row["level"], row["scope_id"]):
            raise AccessDenied(
                "scrittura negata su " + row["level"] + "/" + row["scope_id"]
            )
        if row["revision"] != base_revision:
            raise Conflict(self._public(row))
        if row.get("status") == "locked":
            raise Locked("ricordo bloccato: " + memory_id)
        text = (text or "").strip()[:_TEXT_LIMIT]
        return self._write_revision(
            row, ["text = ?", "revision = revision + 1", "updated_at = ?"],
            [text, time.time()], reindex=True,
        )

    def _write_revision(
        self, previous: dict, columns: list[str], values: list, *,
        reindex: bool = False,
    ) -> dict:
        """Atomically compare, change and index a previously authorized row."""
        key = (previous["id"], previous["level"], previous["scope_id"])
        where = " WHERE id = ? AND level = ? AND scope_id = ?"
        with self._lock, self._db:
            changed = self._db.execute(
                "UPDATE shared_memory SET " + ", ".join(columns) + where
                + " AND revision = ?",
                (*values, *key, previous["revision"]),
            )
            row = self._db.execute("SELECT * FROM shared_memory" + where, key).fetchone()
            if row is None:
                raise KeyError(previous["id"])
            current = self._public(dict(row))
            if changed.rowcount != 1:
                raise Conflict(current)
            if reindex and self._has_fts:
                self._db.execute(
                    "DELETE FROM shared_memory_fts WHERE id = ?", (current["id"],)
                )
                self._db.execute(
                    "INSERT INTO shared_memory_fts (id, title, text) VALUES (?, ?, ?)",
                    (current["id"], current["title"], current["text"]),
                )
        return current

    def patch(
        self,
        level: str,
        scope_id: str,
        memory_id: str,
        actor: dict,
        base_revision: int,
        changes: dict,
        audit_ref: str = "",
    ) -> dict:
        """PATCH additivo (RFC-009 SS3.1, `PATCH /api/memory/{level}/{scope}/{id}`):
        stessa concorrenza ottimistica di `update`, su `text`/`title`/
        `importance`/`confidence`/`sensitivity`/`status`/`links`. Un ricordo
        `locked` rifiuta ogni modifica (`Locked`), salvo lo sblocco - un
        cambio di `status` che lo porta fuori da `locked` - riservato al
        proprietario (`OWNER_ROLES`), come le altre azioni riservate del
        server."""
        row = self._row(
            "SELECT * FROM shared_memory WHERE id = ? AND level = ? AND scope_id = ?",
            (memory_id, level, scope_id),
        )
        if row is None:
            raise KeyError(memory_id)
        if not can_write(actor, row["level"], row["scope_id"]):
            raise AccessDenied(
                "scrittura negata su " + row["level"] + "/" + row["scope_id"]
            )
        if row["revision"] != base_revision:
            raise Conflict(self._public(row))

        new_status = changes.get("status", row["status"])
        new_status = self._validate_status(new_status)
        if row["status"] == "locked":
            unlocking = "status" in changes and new_status != "locked"
            if not (unlocking and actor.get("role") in OWNER_ROLES):
                raise Locked("ricordo bloccato: " + memory_id)

        new_sensitivity = self._validate_sensitivity(
            changes.get("sensitivity", row["sensitivity"])
        )
        new_importance = (
            self._validate_unit_interval(changes["importance"], "importance")
            if "importance" in changes
            else _UNSET
        )
        new_confidence = (
            self._validate_unit_interval(changes["confidence"], "confidence")
            if "confidence" in changes
            else _UNSET
        )

        set_clauses = ["revision = revision + 1", "updated_at = ?"]
        args: list = [time.time()]
        if "text" in changes:
            set_clauses.append("text = ?")
            args.append((changes["text"] or "").strip()[:_TEXT_LIMIT])
        if "title" in changes:
            set_clauses.append("title = ?")
            args.append((changes["title"] or "").strip()[:_TITLE_LIMIT])
        if new_importance is not _UNSET:
            set_clauses.append("importance = ?")
            args.append(new_importance)
        if new_confidence is not _UNSET:
            set_clauses.append("confidence = ?")
            args.append(new_confidence)
        if "sensitivity" in changes:
            set_clauses.append("sensitivity = ?")
            args.append(new_sensitivity)
        if "status" in changes:
            set_clauses.append("status = ?")
            args.append(new_status)
        if "links" in changes:
            set_clauses.append("links = ?")
            args.append(json.dumps(changes["links"] or []))
        if audit_ref:
            set_clauses.append("audit_ref = ?")
            args.append(audit_ref)
        return self._write_revision(
            row, set_clauses, args, reindex="text" in changes or "title" in changes
        )

    def archive(
        self,
        level: str,
        scope_id: str,
        memory_id: str,
        actor: dict,
        audit_ref: str = "",
        *,
        base_revision: int | None = None,
    ) -> dict:
        """`DELETE /api/memory/{level}/{scope}/{id}`: archiviazione logica
        (`status = 'archived'`), mai cancellazione fisica - la riga resta,
        solo non compare piu' nella ricerca di default. Un `locked` non si
        archivia."""
        row = self._row(
            "SELECT * FROM shared_memory WHERE id = ? AND level = ? AND scope_id = ?",
            (memory_id, level, scope_id),
        )
        if row is None:
            raise KeyError(memory_id)
        if not can_write(actor, row["level"], row["scope_id"]):
            raise AccessDenied(
                "scrittura negata su " + row["level"] + "/" + row["scope_id"]
            )
        if base_revision is not None and row["revision"] != base_revision:
            raise Conflict(self._public(row))
        if row["status"] == "locked":
            raise Locked("ricordo bloccato: " + memory_id)
        set_clauses = [
            "status = 'archived'",
            "revision = revision + 1",
            "updated_at = ?",
        ]
        args: list = [time.time()]
        if audit_ref:
            set_clauses.append("audit_ref = ?")
            args.append(audit_ref)
        return self._write_revision(row, set_clauses, args)

    # -- lettura ---------------------------------------------------------

    def recall(
        self,
        actor: dict,
        level: str,
        scope_id: str,
        limit: int = 10,
    ) -> list[dict]:
        """I ricordi visibili all'attore in questo livello/ambito, piu' recenti prima.
        Ogni ricordo restituito aggiorna il proprio `last_used_at`."""
        if not can_read(actor, level, scope_id):
            raise AccessDenied("lettura negata su " + level + "/" + scope_id)
        self.purge_expired()
        rows = self._rows(
            "SELECT * FROM shared_memory WHERE level = ? AND scope_id = ?"
            " ORDER BY created_at DESC LIMIT ?",
            (level, scope_id, limit),
        )
        if rows:
            now = time.time()
            with self._lock:
                self._db.executemany(
                    "UPDATE shared_memory SET last_used_at = ? WHERE id = ?",
                    [(now, r["id"]) for r in rows],
                )
                self._db.commit()
            for r in rows:
                r["last_used_at"] = now
        return [self._public(r) for r in rows]

    def search(
        self,
        actor: dict,
        query: str = "",
        levels: list[str] | None = None,
        status: str | None = None,
        limit: int = 20,
        *,
        scope_id: str | None = None,
    ) -> list[dict]:
        """Ricerca libera su `shared_memory` (RFC-009 SS3.1, `GET
        /api/memory/search`): FTS5 se il driver SQLite lo offre, altrimenti
        LIKE parametrizzato - mai una stringa interpolata nella query. Esclude
        `archived` di default, filtra per livello/stato, rispetta l'ACL di
        `can_read` riga per riga (chi non vede un livello non lo trova)."""
        self.purge_expired()
        wanted_levels = [lv for lv in (levels or LEVELS) if lv in LEVELS]
        if not wanted_levels:
            return []
        query = (query or "").strip()
        rows: list[dict]
        if query:
            candidate_ids = self._fts_candidates(query, scope_id)
            if candidate_ids is not None:
                if not candidate_ids:
                    rows = []
                else:
                    placeholders = ",".join("?" for _ in candidate_ids)
                    fetched = self._rows(
                        f"SELECT * FROM shared_memory WHERE id IN ({placeholders})",
                        tuple(candidate_ids),
                    )
                    order = {mid: i for i, mid in enumerate(candidate_ids)}
                    fetched.sort(key=lambda r: order.get(r["id"], len(order)))
                    rows = fetched
            else:
                like = f"%{query}%"
                scoped = " AND scope_id = ?" if scope_id is not None else ""
                args = (like, like, scope_id) if scoped else (like, like)
                rows = self._rows(
                    "SELECT * FROM shared_memory WHERE (text LIKE ? OR title LIKE ?)"
                    + scoped + " ORDER BY created_at DESC LIMIT ?",
                    (*args, _SEARCH_CANDIDATE_CAP),
                )
        else:
            scoped = " WHERE scope_id = ?" if scope_id is not None else ""
            args = (scope_id,) if scoped else ()
            rows = self._rows(
                "SELECT * FROM shared_memory" + scoped + " ORDER BY created_at DESC LIMIT ?",
                (*args, _SEARCH_CANDIDATE_CAP),
            )
        query_words = _words(query)
        scored: list[tuple[float, dict]] = []
        for row in rows:
            if row["level"] not in wanted_levels or (
                scope_id is not None and row["scope_id"] != scope_id
            ):
                continue
            if status:
                if row["status"] != status:
                    continue
            elif row["status"] == "archived":
                continue
            if not can_read(actor, row["level"], row["scope_id"]):
                continue
            scored.append((_overlap_score(query_words, row["text"], row["title"]), row))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [
            dict(self._public(row), score=round(score, 4))
            for score, row in scored[:limit]
        ]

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
        try:
            links = json.loads(row["links"]) if row.get("links") else []
        except (json.JSONDecodeError, TypeError):
            links = []
        return {
            "id": row["id"],
            "level": row["level"],
            "scopeId": row["scope_id"],
            "text": row["text"],
            "kind": row["kind"],
            "actor": row["actor"],
            "revision": row["revision"],
            "expiresAt": row["expires_at"],
            "title": row.get("title") or "",
            "status": row.get("status") or "active",
            "importance": row.get("importance"),
            "confidence": row.get("confidence"),
            "sensitivity": row.get("sensitivity") or "internal",
            "sourceKind": row.get("source_kind") or "",
            "sourceRef": row.get("source_ref") or "",
            "createdAt": row["created_at"],
            "updatedAt": row.get("updated_at"),
            "lastUsedAt": row.get("last_used_at"),
            "links": links,
            "auditRef": row.get("audit_ref") or "",
        }
