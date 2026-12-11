"""Archivio dei progetti noti (tabella `projects`, spec Progetti sez. 2.4; tappa PG2).

Una riga per progetto: la `ProjectCard` in JSON, validata dal contratto in scrittura e in
lettura. Lo `Store` lo crea sulla sua connessione e sul suo lock, come `WorkflowStore`.
Archiviare toglie il progetto dall'elenco attivo; nessun file su disco viene toccato.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import replace

from .contracts.project_card import ProjectCard

__all__ = ["SCHEMA", "ProjectArchive"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    project_id  TEXT PRIMARY KEY,
    card        TEXT NOT NULL,
    archived    INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
"""


class ProjectArchive:
    def __init__(self, db: sqlite3.Connection, lock: threading.RLock) -> None:
        self._db = db
        self._lock = lock
        with self._lock, self._db:
            self._db.executescript(SCHEMA)

    def save(self, card: ProjectCard) -> ProjectCard:
        if not isinstance(card, ProjectCard):
            raise TypeError("serve una ProjectCard")
        now = time.time()
        text = json.dumps(card.to_dict(), ensure_ascii=False, sort_keys=True)
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO projects (project_id, card, archived, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT(project_id) DO UPDATE SET"
                " card = excluded.card, archived = excluded.archived,"
                " updated_at = excluded.updated_at",
                (card.project_id, text, int(card.archived), now, now),
            )
        return card

    def get(self, project_id: str) -> ProjectCard | None:
        with self._lock:
            row = self._db.execute(
                "SELECT card FROM projects WHERE project_id = ?", (project_id,)
            ).fetchone()
        return ProjectCard.from_dict(json.loads(row[0])) if row else None

    def cards(self, include_archived: bool = False) -> list[ProjectCard]:
        sql = "SELECT card FROM projects"
        if not include_archived:
            sql += " WHERE archived = 0"
        with self._lock:
            rows = self._db.execute(sql + " ORDER BY created_at, project_id").fetchall()
        return [ProjectCard.from_dict(json.loads(row[0])) for row in rows]

    def archive(self, project_id: str) -> bool:
        card = self.get(project_id)
        if card is None:
            return False
        self.save(replace(card, archived=True))
        return True
