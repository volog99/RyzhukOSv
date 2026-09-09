"""Everything the hub remembers: agents, credentials, rooms, messages.

SQLite through the standard library, one file under data/. No migration
framework: the schema is created if missing and altered by explicit steps, which
is enough for a tool that runs on one machine.

Secrets never sit in plain text on disk when the platform can avoid it. On
Windows they go through DPAPI (CryptProtectData), which ties the ciphertext to
this user account; elsewhere they are stored with a marker that says plainly
that they are not encrypted, because a secret that pretends to be protected is
worse than one that admits it is not.
"""

from __future__ import annotations

import base64
import json
import os
import sqlite3
import sys
import threading
import time
import uuid
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "hub.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS credentials (
    id          TEXT PRIMARY KEY,
    provider    TEXT NOT NULL,
    label       TEXT NOT NULL,
    secret      TEXT NOT NULL,
    base_url    TEXT DEFAULT '',
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS agents (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    kind          TEXT NOT NULL,            -- api | terminal | browser
    provider      TEXT NOT NULL DEFAULT '', -- anthropic | openai | deepseek | openrouter | ollama | custom
    credential_id TEXT DEFAULT '',
    model         TEXT DEFAULT '',
    base_url      TEXT DEFAULT '',
    role          TEXT DEFAULT '',
    capabilities  TEXT DEFAULT '[]',
    instructions  TEXT DEFAULT '',
    params        TEXT DEFAULT '{}',
    enabled       INTEGER NOT NULL DEFAULT 1,
    created_at    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS rooms (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    topic       TEXT DEFAULT '',
    mode        TEXT NOT NULL DEFAULT 'manual',   -- manual | round | auto
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS room_members (
    room_id   TEXT NOT NULL,
    agent_id  TEXT NOT NULL,
    position  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (room_id, agent_id)
);

CREATE TABLE IF NOT EXISTS messages (
    id          TEXT PRIMARY KEY,
    thread      TEXT NOT NULL,        -- agent:<id> oppure room:<id>
    role        TEXT NOT NULL,        -- user | agent | system | error
    author      TEXT NOT NULL,        -- nome mostrato
    agent_id    TEXT DEFAULT '',
    text        TEXT NOT NULL,
    tokens_in   INTEGER DEFAULT 0,
    tokens_out  INTEGER DEFAULT 0,
    cost_usd    REAL DEFAULT 0,
    ms          INTEGER DEFAULT 0,
    created_at  REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_thread ON messages (thread, created_at);
"""


# ---------------------------------------------------------------- secrets

def _dpapi(data: bytes, unprotect: bool) -> bytes | None:
    """Windows DPAPI, through ctypes. None when it is not available."""
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_char))]

        source = BLOB(len(data), ctypes.cast(ctypes.create_string_buffer(data),
                                             ctypes.POINTER(ctypes.c_char)))
        result = BLOB()
        crypt = ctypes.windll.crypt32
        call = crypt.CryptUnprotectData if unprotect else crypt.CryptProtectData
        args = ([ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)]
                if not unprotect else
                [ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)])
        if not call(*args):
            return None
        try:
            return ctypes.string_at(result.pbData, result.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(result.pbData)
    except Exception:      # noqa: BLE001 - any failure means "no DPAPI here"
        return None


def seal(secret: str) -> str:
    """Protects a secret for storage. The prefix says how, so reading is honest."""
    raw = secret.encode("utf-8")
    sealed = _dpapi(raw, unprotect=False)
    if sealed is not None:
        return "dpapi:" + base64.b64encode(sealed).decode("ascii")
    return "plain:" + base64.b64encode(raw).decode("ascii")


def unseal(stored: str) -> str:
    if stored.startswith("dpapi:"):
        raw = _dpapi(base64.b64decode(stored[6:]), unprotect=True)
        return (raw or b"").decode("utf-8", "replace")
    if stored.startswith("plain:"):
        return base64.b64decode(stored[6:]).decode("utf-8", "replace")
    return stored


def secret_protection() -> str:
    """What the platform can actually promise about stored secrets."""
    return "DPAPI di Windows" if _dpapi(b"x", False) is not None else "nessuna (solo base64)"


# ---------------------------------------------------------------- store

def _now() -> float:
    return time.time()


def _id() -> str:
    return uuid.uuid4().hex[:12]


class Store:
    """One SQLite file, one lock, plain dictionaries out."""

    def __init__(self, path: Path = DB_PATH) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(SCHEMA)
            self._db.commit()

    def _write(self, sql: str, args: tuple = ()) -> None:
        with self._lock:
            self._db.execute(sql, args)
            self._db.commit()

    def _rows(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    def _row(self, sql: str, args: tuple = ()) -> dict | None:
        rows = self._rows(sql, args)
        return rows[0] if rows else None

    # -- credentials ---------------------------------------------------

    def add_credential(self, provider: str, label: str, secret: str,
                       base_url: str = "") -> dict:
        cred_id = _id()
        self._write(
            "INSERT INTO credentials (id, provider, label, secret, base_url, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (cred_id, provider, label or provider, seal(secret), base_url, _now()))
        return self.credential(cred_id)

    def credential(self, cred_id: str) -> dict | None:
        row = self._row("SELECT * FROM credentials WHERE id = ?", (cred_id,))
        return self._public_credential(row) if row else None

    def credential_secret(self, cred_id: str) -> str:
        row = self._row("SELECT secret FROM credentials WHERE id = ?", (cred_id,))
        return unseal(row["secret"]) if row else ""

    def credentials(self) -> list[dict]:
        return [self._public_credential(r)
                for r in self._rows("SELECT * FROM credentials ORDER BY created_at")]

    def delete_credential(self, cred_id: str) -> None:
        self._write("DELETE FROM credentials WHERE id = ?", (cred_id,))

    @staticmethod
    def _public_credential(row: dict) -> dict:
        """A credential leaves the store without its secret. Ever."""
        secret = unseal(row["secret"])
        return {
            "id": row["id"],
            "provider": row["provider"],
            "label": row["label"],
            "baseUrl": row["base_url"],
            "hint": ("..." + secret[-4:]) if len(secret) > 8 else "(corta)",
            "protection": "dpapi" if row["secret"].startswith("dpapi:") else "base64",
            "createdAt": row["created_at"],
        }

    # -- agents --------------------------------------------------------

    def add_agent(self, **fields) -> dict:
        agent_id = _id()
        self._write(
            "INSERT INTO agents (id, name, kind, provider, credential_id, model,"
            " base_url, role, capabilities, instructions, params, enabled, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (agent_id,
             fields.get("name") or "senza nome",
             fields.get("kind") or "api",
             fields.get("provider") or "",
             fields.get("credentialId") or "",
             fields.get("model") or "",
             fields.get("baseUrl") or "",
             fields.get("role") or "",
             json.dumps(fields.get("capabilities") or [], ensure_ascii=False),
             fields.get("instructions") or "",
             json.dumps(fields.get("params") or {}, ensure_ascii=False),
             1 if fields.get("enabled", True) else 0,
             _now()))
        return self.agent(agent_id)

    def update_agent(self, agent_id: str, **fields) -> dict | None:
        allowed = {
            "name": "name", "kind": "kind", "provider": "provider",
            "credentialId": "credential_id", "model": "model", "baseUrl": "base_url",
            "role": "role", "instructions": "instructions",
        }
        sets, args = [], []
        for key, column in allowed.items():
            if key in fields:
                sets.append(column + " = ?")
                args.append(fields[key] or "")
        if "capabilities" in fields:
            sets.append("capabilities = ?")
            args.append(json.dumps(fields["capabilities"] or [], ensure_ascii=False))
        if "params" in fields:
            sets.append("params = ?")
            args.append(json.dumps(fields["params"] or {}, ensure_ascii=False))
        if "enabled" in fields:
            sets.append("enabled = ?")
            args.append(1 if fields["enabled"] else 0)
        if sets:
            args.append(agent_id)
            self._write("UPDATE agents SET " + ", ".join(sets) + " WHERE id = ?", tuple(args))
        return self.agent(agent_id)

    def agent(self, agent_id: str) -> dict | None:
        row = self._row("SELECT * FROM agents WHERE id = ?", (agent_id,))
        return self._public_agent(row) if row else None

    def agents(self) -> list[dict]:
        return [self._public_agent(r)
                for r in self._rows("SELECT * FROM agents ORDER BY created_at")]

    def delete_agent(self, agent_id: str) -> None:
        self._write("DELETE FROM agents WHERE id = ?", (agent_id,))
        self._write("DELETE FROM room_members WHERE agent_id = ?", (agent_id,))
        self._write("DELETE FROM messages WHERE thread = ?", ("agent:" + agent_id,))

    def _public_agent(self, row: dict) -> dict:
        stats = self._row(
            "SELECT COUNT(*) AS n, COALESCE(SUM(tokens_in), 0) AS ti,"
            " COALESCE(SUM(tokens_out), 0) AS tokens_out_sum,"
            " COALESCE(SUM(cost_usd), 0) AS cost FROM messages WHERE agent_id = ?",
            (row["id"],)) or {}
        return {
            "id": row["id"],
            "name": row["name"],
            "kind": row["kind"],
            "provider": row["provider"],
            "credentialId": row["credential_id"],
            "model": row["model"],
            "baseUrl": row["base_url"],
            "role": row["role"],
            "capabilities": json.loads(row["capabilities"] or "[]"),
            "instructions": row["instructions"],
            "params": json.loads(row["params"] or "{}"),
            "enabled": bool(row["enabled"]),
            "createdAt": row["created_at"],
            "messages": stats.get("n", 0),
            "tokensIn": stats.get("ti", 0),
            "tokensOut": stats.get("tokens_out_sum", 0),
            "costUsd": round(stats.get("cost", 0) or 0, 4),
        }

    # -- rooms ---------------------------------------------------------

    def add_room(self, name: str, topic: str = "", mode: str = "manual") -> dict:
        room_id = _id()
        self._write("INSERT INTO rooms (id, name, topic, mode, created_at)"
                    " VALUES (?, ?, ?, ?, ?)", (room_id, name, topic, mode, _now()))
        return self.room(room_id)

    def update_room(self, room_id: str, **fields) -> dict | None:
        for key, column in (("name", "name"), ("topic", "topic"), ("mode", "mode")):
            if key in fields:
                self._write("UPDATE rooms SET " + column + " = ? WHERE id = ?",
                            (fields[key], room_id))
        return self.room(room_id)

    def room(self, room_id: str) -> dict | None:
        row = self._row("SELECT * FROM rooms WHERE id = ?", (room_id,))
        if not row:
            return None
        members = self._rows(
            "SELECT agent_id, position FROM room_members WHERE room_id = ? ORDER BY position",
            (room_id,))
        return {
            "id": row["id"], "name": row["name"], "topic": row["topic"],
            "mode": row["mode"], "createdAt": row["created_at"],
            "members": [m["agent_id"] for m in members],
        }

    def rooms(self) -> list[dict]:
        return [self.room(r["id"])
                for r in self._rows("SELECT id FROM rooms ORDER BY created_at")]

    def delete_room(self, room_id: str) -> None:
        self._write("DELETE FROM rooms WHERE id = ?", (room_id,))
        self._write("DELETE FROM room_members WHERE room_id = ?", (room_id,))
        self._write("DELETE FROM messages WHERE thread = ?", ("room:" + room_id,))

    def set_room_members(self, room_id: str, agent_ids: list[str]) -> dict | None:
        self._write("DELETE FROM room_members WHERE room_id = ?", (room_id,))
        for position, agent_id in enumerate(agent_ids):
            self._write("INSERT INTO room_members (room_id, agent_id, position)"
                        " VALUES (?, ?, ?)", (room_id, agent_id, position))
        return self.room(room_id)

    # -- messages ------------------------------------------------------

    def add_message(self, thread: str, role: str, author: str, text: str,
                    agent_id: str = "", tokens_in: int = 0, tokens_out: int = 0,
                    cost_usd: float = 0.0, ms: int = 0) -> dict:
        message_id = _id()
        created = _now()
        self._write(
            "INSERT INTO messages (id, thread, role, author, agent_id, text,"
            " tokens_in, tokens_out, cost_usd, ms, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (message_id, thread, role, author, agent_id, text,
             tokens_in, tokens_out, cost_usd, ms, created))
        return {
            "id": message_id, "thread": thread, "role": role, "author": author,
            "agentId": agent_id, "text": text, "tokensIn": tokens_in,
            "tokensOut": tokens_out, "costUsd": cost_usd, "ms": ms,
            "createdAt": created,
        }

    def messages(self, thread: str, limit: int = 200) -> list[dict]:
        rows = self._rows(
            "SELECT * FROM messages WHERE thread = ? ORDER BY created_at DESC LIMIT ?",
            (thread, limit))
        rows.reverse()
        return [{
            "id": r["id"], "thread": r["thread"], "role": r["role"],
            "author": r["author"], "agentId": r["agent_id"], "text": r["text"],
            "tokensIn": r["tokens_in"], "tokensOut": r["tokens_out"],
            "costUsd": r["cost_usd"], "ms": r["ms"], "createdAt": r["created_at"],
        } for r in rows]

    def clear_thread(self, thread: str) -> None:
        self._write("DELETE FROM messages WHERE thread = ?", (thread,))

    def totals(self) -> dict:
        row = self._row(
            "SELECT COUNT(*) AS n, COALESCE(SUM(tokens_in), 0) AS ti,"
            " COALESCE(SUM(tokens_out), 0) AS to_, COALESCE(SUM(cost_usd), 0) AS cost"
            " FROM messages") or {}
        return {
            "messages": row.get("n", 0),
            "tokensIn": row.get("ti", 0),
            "tokensOut": row.get("to_", 0),
            "costUsd": round(row.get("cost", 0) or 0, 4),
        }
