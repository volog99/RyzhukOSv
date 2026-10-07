"""What an agent keeps when the conversation is gone.

Two kinds, borrowed from the tiered designs that work (MemGPT's core blocks
over an archive it searches on demand), carried by SQLite:

    appunti     poche righe fisse, sempre nel prompt: chi sono gli altri,
                cosa si e' deciso, come va fatta una certa cosa
    archivio    tutto il resto, cercato per parole quando serve, mai
                caricato per intero

The agent writes them itself, in the same way it does everything else here -
a fenced block inside an ordinary reply - because a memory the operator has to
fill in by hand is a memory nobody fills in.

Search is FTS5 when SQLite has it and LIKE when it does not. That fallback is
not a detail: the whole point of this project is to run wherever Python runs,
and a feature that needs a compile option is a feature that breaks on somebody
else's machine.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import uuid

BLOCK = re.compile(r"```(?:memoria|memory)\s*\n(.*?)```", re.S)

CORE_LIMIT = 12  # righe di appunti tenute nel prompt
RECALL_LIMIT = 5  # ricordi ripescati dall'archivio per turno
LINE_LIMIT = 400  # caratteri per riga di appunti

PROTOCOL = """Hai una memoria che sopravvive alla conversazione. Per usarla scrivi:

```memoria
{"appunto": "quello che vuoi ricordare sempre"}
{"archivia": "un fatto che potrebbe servirti piu' avanti"}
{"dimentica": "parte del testo dell'appunto da togliere"}
```

Scrivi un appunto solo per cio' che cambia il tuo lavoro futuro: decisioni
prese, vincoli, preferenze di chi ti ha dato il compito. Non ricopiare la
conversazione: quella si ritrova da sola.
"""


def parse(text: str) -> list[dict]:
    """The memory operations in a reply, one per JSON object."""
    found = []
    for match in BLOCK.finditer(text or ""):
        for line in match.group(1).splitlines():
            line = line.strip().rstrip(",")
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                found.append(row)
    return found


def compose(core: list[dict], recalled: list[dict]) -> str:
    """The memory as the agent reads it, or nothing at all when it is empty."""
    parts = []
    if core:
        parts.append("APPUNTI (tuoi, da conversazioni precedenti)")
        parts += [f"- {row['text']}" for row in core]
    if recalled:
        parts.append("")
        parts.append("DALL'ARCHIVIO, perche' sembra pertinente a questo turno")
        parts += [f"- {row['text']}" for row in recalled]
    return "\n".join(parts)


def keywords(text: str, most: int = 8) -> list[str]:
    """The words worth searching for: long ones, without repetitions."""
    seen, out = set(), []
    for word in re.findall(r"[\w']{4,}", (text or "").lower()):
        if word in seen:
            continue
        seen.add(word)
        out.append(word)
        if len(out) >= most:
            break
    return out


def _cosine(a: list[float], b: list[float]) -> float:
    """Similarity between two embeddings, from 0 (nothing in common) to 1 (equal)."""
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if not norm_a or not norm_b:
        return 0.0
    return dot / (norm_a * norm_b)


class Memories:
    """The two kinds of memory, over the same SQLite file as everything else."""

    def __init__(self, db: sqlite3.Connection, lock, embed=None) -> None:
        self._db = db
        self._lock = lock
        self.searchable = False
        self.embed = embed  # callable(text) -> list[float] | None, o None
        with self._lock:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS memories ("
                " id TEXT PRIMARY KEY, agent_id TEXT NOT NULL,"
                " kind TEXT NOT NULL, text TEXT NOT NULL,"
                " created_at REAL NOT NULL)"
            )
            self._db.execute(
                "CREATE INDEX IF NOT EXISTS idx_memories_agent"
                " ON memories (agent_id, kind, created_at)"
            )
            if self.embed is not None:
                self._db.execute(
                    "CREATE TABLE IF NOT EXISTS memory_embeddings ("
                    " memory_id TEXT PRIMARY KEY, embedding TEXT NOT NULL)"
                )
            try:
                self._db.execute(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts"
                    " USING fts5(text, content='memories', content_rowid='rowid')"
                )
                self.searchable = True
            except sqlite3.OperationalError:
                self.searchable = False  # niente FTS5: si cerca con LIKE
            self._db.commit()

    def _embedding(self, text: str) -> list[float] | None:
        """The vector for a piece of text, or None when embeddings are off/down."""
        if self.embed is None or not (text or "").strip():
            return None
        try:
            vector = self.embed(text)
        except Exception:  # noqa: BLE001 - il recall non muore per un vettore
            return None
        return vector if isinstance(vector, list) and vector else None

    def _rows(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    def add(
        self, agent_id: str, text: str, kind: str = "appunto", new_id: str = ""
    ) -> dict:
        text = (text or "").strip()[:LINE_LIMIT]
        if not text:
            return {}
        new_id = new_id or uuid.uuid4().hex[:12]
        with self._lock:
            self._db.execute(
                "INSERT INTO memories (id, agent_id, kind, text, created_at)"
                " VALUES (?, ?, ?, ?, strftime('%s','now'))",
                (new_id, agent_id, kind, text),
            )
            if self.searchable:
                self._db.execute(
                    "INSERT INTO memories_fts (rowid, text)"
                    " SELECT rowid, text FROM memories WHERE id = ?",
                    (new_id,),
                )
            self._db.commit()
        # L'embedding fuori dal lock: e' una chiamata di rete, non deve bloccare
        # chi scrive. Solo l'archivio serve al recall semantico.
        if kind == "archivio":
            vector = self._embedding(text)
            if vector is not None:
                with self._lock:
                    self._db.execute(
                        "INSERT OR REPLACE INTO memory_embeddings"
                        " (memory_id, embedding) VALUES (?, ?)",
                        (new_id, json.dumps(vector)),
                    )
                    self._db.commit()
        return {"id": new_id, "agentId": agent_id, "kind": kind, "text": text}

    def forget(self, agent_id: str, fragment: str) -> int:
        """Removes the notes containing a fragment. Returns how many went."""
        fragment = (fragment or "").strip()
        if not fragment:
            return 0
        rows = self._rows(
            "SELECT id, rowid FROM memories WHERE agent_id = ? AND text LIKE ?",
            (agent_id, f"%{fragment}%"),
        )
        with self._lock:
            for row in rows:
                self._db.execute("DELETE FROM memories WHERE id = ?", (row["id"],))
                if self.searchable:
                    self._db.execute(
                        "DELETE FROM memories_fts WHERE rowid = ?", (row["rowid"],)
                    )
                if self.embed is not None:
                    self._db.execute(
                        "DELETE FROM memory_embeddings WHERE memory_id = ?",
                        (row["id"],),
                    )
            self._db.commit()
        return len(rows)

    def core(self, agent_id: str, limit: int = CORE_LIMIT) -> list[dict]:
        return self._rows(
            "SELECT id, text, created_at FROM memories"
            " WHERE agent_id = ? AND kind = 'appunto'"
            " ORDER BY created_at DESC LIMIT ?",
            (agent_id, limit),
        )[::-1]

    def all_of(self, agent_id: str, limit: int = 200) -> list[dict]:
        return self._rows(
            "SELECT id, kind, text, created_at FROM memories WHERE agent_id = ?"
            " ORDER BY created_at DESC LIMIT ?",
            (agent_id, limit),
        )

    def search(
        self, agent_id: str, words: list[str], limit: int = RECALL_LIMIT
    ) -> list[dict]:
        """The archived lines that match, best first. Empty when nothing does."""
        words = [w for w in words if w]
        if not words:
            return []
        if self.searchable:
            query = " OR ".join(words)
            try:
                return self._rows(
                    "SELECT m.id, m.text FROM memories_fts f"
                    " JOIN memories m ON m.rowid = f.rowid"
                    " WHERE memories_fts MATCH ? AND m.agent_id = ?"
                    "   AND m.kind = 'archivio'"
                    " ORDER BY bm25(memories_fts) LIMIT ?",
                    (query, agent_id, limit),
                )
            except sqlite3.OperationalError:
                pass
        clauses = " OR ".join(["text LIKE ?"] * len(words))
        return self._rows(
            "SELECT id, text FROM memories WHERE agent_id = ? AND kind = 'archivio'"
            f" AND ({clauses}) ORDER BY created_at DESC LIMIT ?",
            (agent_id, *[f"%{w}%" for w in words], limit),
        )

    def recall(
        self, agent_id: str, question: str, limit: int = RECALL_LIMIT
    ) -> list[dict]:
        """Archive lines that bear on the question: by keyword first, by meaning
        when embeddings are on. Best first, deduplicated, capped."""
        found = self.search(agent_id, keywords(question), limit)
        if self.embed is not None and len(found) < limit:
            found += self._semantic(agent_id, question, limit)
        seen, out = set(), []
        for row in found:
            if row["id"] in seen:
                continue
            seen.add(row["id"])
            out.append(row)
            if len(out) >= limit:
                break
        return out

    def _semantic(self, agent_id: str, question: str, limit: int) -> list[dict]:
        """The archived lines nearest to the question, by cosine similarity."""
        vector = self._embedding(question)
        if vector is None:
            return []
        rows = self._rows(
            "SELECT m.id, m.text, e.embedding FROM memories m"
            " JOIN memory_embeddings e ON e.memory_id = m.id"
            " WHERE m.agent_id = ? AND m.kind = 'archivio'",
            (agent_id,),
        )
        scored = []
        for row in rows:
            try:
                other = json.loads(row["embedding"])
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(other, list):
                continue
            scored.append((_cosine(vector, other), row))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [{"id": row["id"], "text": row["text"]} for _, row in scored[:limit]]
