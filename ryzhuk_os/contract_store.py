from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from enum import Enum
from typing import Any, List

from ryzhuk_os.contracts import EventEnvelope, decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractConflict, canonical_json, utc_now

SCHEMA = """
CREATE TABLE IF NOT EXISTS contract_records (
    contract_type TEXT NOT NULL,
    contract_id TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    project_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (contract_type, contract_id)
);
CREATE INDEX IF NOT EXISTS idx_contract_project
    ON contract_records (contract_type, project_id, status);
CREATE TABLE IF NOT EXISTS domain_events (
    id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    subject TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_correlation
    ON domain_events (correlation_id, occurred_at);
"""


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, Enum):
        return str(value.value)
    return str(value)


class ContractRepository:
    def __init__(self, db: sqlite3.Connection, lock: Any) -> None:
        self._db = db
        self._lock = lock
        self._transaction_state = threading.local()
        self._workflow_store: Any = None
        with self._lock:
            if self._db.row_factory is None:
                self._db.row_factory = sqlite3.Row
            self._db.executescript(SCHEMA)
            self._db.commit()

    def shares_storage(self, db: sqlite3.Connection, lock: Any) -> bool:
        return self._db is db and self._lock is lock

    def workflow_store(self) -> Any:
        """Il WorkflowStore sulla stessa connessione e lo stesso lock (per `WorkflowEngine`)."""
        cached = self._workflow_store
        if cached is None:
            from .durable import WorkflowStore

            cached = WorkflowStore(self._db, self._lock)
            self._workflow_store = cached
        return cached

    def _access(self):
        return nullcontext() if getattr(self._transaction_state, "active", False) else self._lock

    @contextmanager
    def transaction(self):
        """Serialize reads and writes across connections; roll back the whole group."""
        if getattr(self._transaction_state, "active", False):
            raise RuntimeError("nested contract transaction")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            self._transaction_state.active = True
            try:
                yield
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise
            finally:
                self._transaction_state.active = False

    def _write(self):
        return (
            nullcontext()
            if getattr(self._transaction_state, "active", False)
            else self.transaction()
        )

    def _revision(self, contract_type: str, contract_id: str) -> int:
        row = self._db.execute(
            "SELECT revision FROM contract_records WHERE contract_type=? AND contract_id=?",
            (contract_type, contract_id),
        ).fetchone()
        return int(row["revision"]) if row else 0

    def _stamp(self, contract: Any, revision: int, updated_at: str) -> Any:
        if not hasattr(contract, "revision"):
            return contract
        if hasattr(contract, "updated_at"):
            return replace(contract, revision=revision, updated_at=updated_at)
        return replace(contract, revision=revision)

    def save(self, contract: Any, expected_revision: int | None = None) -> int:
        with self._write():
            contract_type = contract.CONTRACT_TYPE
            contract_id = contract.id
            current = self._revision(contract_type, contract_id)
            if expected_revision is None:
                expected_revision = current
            if current != expected_revision:
                raise ContractConflict(
                    f"{contract_type}/{contract_id}: expected revision"
                    f" {expected_revision}, found {current}"
                )
            next_revision = current + 1
            stored = self._stamp(contract, next_revision, utc_now())
            payload = canonical_json(encode_contract(stored))
            now = utc_now()
            self._db.execute(
                "INSERT INTO contract_records"
                " (contract_type, contract_id, schema_version, project_id, status,"
                " revision, payload, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(contract_type, contract_id) DO UPDATE SET"
                " schema_version=excluded.schema_version,"
                " project_id=excluded.project_id,"
                " status=excluded.status,"
                " revision=excluded.revision,"
                " payload=excluded.payload,"
                " updated_at=excluded.updated_at",
                (
                    contract_type,
                    contract_id,
                    _text(getattr(stored, "schema_version", "")),
                    _text(getattr(stored, "project_id", "")),
                    _text(getattr(stored, "status", getattr(stored, "state", ""))),
                    next_revision,
                    payload,
                    now,
                    now,
                ),
            )
            event = EventEnvelope.new(
                event_type=f"ryzhukos.{contract_type}.saved.v1",
                source="ryzhukos://ryzhuk_os",
                subject=f"{contract_type}/{contract_id}",
                data={
                    "contractType": contract_type,
                    "contractId": contract_id,
                    "revision": next_revision,
                },
                correlation_id=getattr(stored, "correlation_id", "") or contract_id,
            )
            self._db.execute(
                "INSERT INTO domain_events (id, event_type, subject, correlation_id,"
                " occurred_at, payload) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    event.id,
                    event.event_type,
                    event.subject,
                    event.correlation_id,
                    event.time,
                    canonical_json(encode_contract(event)),
                ),
            )
            return next_revision

    def get(self, contract_type: str, contract_id: str) -> Any:
        with self._access():
            row = self._db.execute(
                "SELECT payload FROM contract_records WHERE contract_type=? AND contract_id=?",
                (contract_type, contract_id),
            ).fetchone()
            if not row:
                return None
            return decode_contract(json.loads(row["payload"]))

    def list(self, contract_type: str, project_id: str = "", status: str = "") -> List[Any]:
        with self._access():
            sql = "SELECT payload FROM contract_records WHERE contract_type=?"
            args: List[Any] = [contract_type]
            if project_id:
                sql += " AND project_id=?"
                args.append(project_id)
            if status:
                sql += " AND status=?"
                args.append(status)
            sql += " ORDER BY revision"
            rows = self._db.execute(sql, args).fetchall()
            return [decode_contract(json.loads(r["payload"])) for r in rows]

    def append_event(self, event: Any) -> None:
        with self._write():
            self._db.execute(
                "INSERT INTO domain_events (id, event_type, subject, correlation_id,"
                " occurred_at, payload) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    event.id,
                    event.event_type,
                    event.subject,
                    event.correlation_id,
                    event.time,
                    canonical_json(encode_contract(event)),
                ),
            )

    def events(self, correlation_id: str = "") -> List[Any]:
        with self._access():
            if correlation_id:
                rows = self._db.execute(
                    "SELECT payload FROM domain_events WHERE correlation_id=? ORDER BY occurred_at",
                    (correlation_id,),
                ).fetchall()
            else:
                rows = self._db.execute(
                    "SELECT payload FROM domain_events ORDER BY occurred_at"
                ).fetchall()
            return [decode_contract(json.loads(r["payload"])) for r in rows]
