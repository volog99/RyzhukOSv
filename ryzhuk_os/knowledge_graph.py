"""Il System Knowledge Graph del Governor (§12): un gemello digitale interrogabile.

Collega componenti, versioni, modelli, strumenti, plugin, policy, dipendenze,
incidenti, proposte, esperimenti, modifiche e risultati. Non e' una memoria
libera: ogni nodo conserva provenienza, trust level e validita' temporale, e il
contenuto recuperato non diventa istruzione.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from ryzhuk_os.contracts.common import canonical_json
from ryzhuk_os.contracts.graph import KnowledgeEdge, KnowledgeNode

GRAPH_SCHEMA = """
CREATE TABLE IF NOT EXISTS knowledge_nodes (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    provenance TEXT NOT NULL,
    trust_level TEXT NOT NULL,
    valid_until TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_knowledge_nodes_kind
    ON knowledge_nodes (kind, label);
CREATE TABLE IF NOT EXISTS knowledge_edges (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    target TEXT NOT NULL,
    relation TEXT NOT NULL,
    provenance TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_knowledge_edges_source
    ON knowledge_edges (source, relation);
CREATE INDEX IF NOT EXISTS idx_knowledge_edges_target
    ON knowledge_edges (target, relation);
"""


def _new_id() -> str:
    return uuid.uuid4().hex


class KnowledgeGraph:
    """Il grafo, sopra la stessa connessione SQLite dello Store."""

    def __init__(self, db: sqlite3.Connection, lock: Any) -> None:
        self._db = db
        self._lock = lock
        with self._lock:
            self._db.executescript(GRAPH_SCHEMA)
            self._db.commit()

    def upsert_node(self, node: KnowledgeNode) -> KnowledgeNode:
        with self._lock:
            self._db.execute(
                "INSERT INTO knowledge_nodes"
                " (id, kind, label, provenance, trust_level, valid_until, payload)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET kind=excluded.kind, label=excluded.label,"
                " provenance=excluded.provenance, trust_level=excluded.trust_level,"
                " valid_until=excluded.valid_until, payload=excluded.payload",
                (
                    node.id,
                    node.kind,
                    node.label,
                    node.provenance,
                    node.trust_level.value,
                    node.valid_until,
                    canonical_json(node.to_dict()),
                ),
            )
            self._db.commit()
        return node

    def get_node(self, node_id: str) -> KnowledgeNode | None:
        row = self._db.execute(
            "SELECT payload FROM knowledge_nodes WHERE id=?", (node_id,)
        ).fetchone()
        if not row:
            return None
        return KnowledgeNode.from_dict(json.loads(row["payload"]))

    def nodes(self, kind: str = "") -> list[KnowledgeNode]:
        if kind:
            rows = self._db.execute(
                "SELECT payload FROM knowledge_nodes WHERE kind=? ORDER BY label",
                (kind,),
            ).fetchall()
        else:
            rows = self._db.execute(
                "SELECT payload FROM knowledge_nodes ORDER BY label"
            ).fetchall()
        return [KnowledgeNode.from_dict(json.loads(r["payload"])) for r in rows]

    def link(self, edge: KnowledgeEdge) -> KnowledgeEdge:
        with self._lock:
            self._db.execute(
                "INSERT INTO knowledge_edges (id, source, target, relation, provenance, payload)"
                " VALUES (?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET source=excluded.source, target=excluded.target,"
                " relation=excluded.relation, provenance=excluded.provenance, payload=excluded.payload",
                (
                    edge.id,
                    edge.source,
                    edge.target,
                    edge.relation,
                    edge.provenance,
                    canonical_json(edge.to_dict()),
                ),
            )
            self._db.commit()
        return edge

    def edges(self, node_id: str = "") -> list[KnowledgeEdge]:
        if node_id:
            rows = self._db.execute(
                "SELECT payload FROM knowledge_edges WHERE source=? OR target=?",
                (node_id, node_id),
            ).fetchall()
        else:
            rows = self._db.execute("SELECT payload FROM knowledge_edges").fetchall()
        return [KnowledgeEdge.from_dict(json.loads(r["payload"])) for r in rows]

    def neighbors(self, node_id: str, relation: str = "") -> list[KnowledgeNode]:
        if relation:
            rows = self._db.execute(
                "SELECT n.payload FROM knowledge_edges e"
                " JOIN knowledge_nodes n ON n.id = e.target"
                " WHERE e.source=? AND e.relation=?",
                (node_id, relation),
            ).fetchall()
        else:
            rows = self._db.execute(
                "SELECT n.payload FROM knowledge_edges e"
                " JOIN knowledge_nodes n ON n.id = e.target"
                " WHERE e.source=?",
                (node_id,),
            ).fetchall()
        return [KnowledgeNode.from_dict(json.loads(r["payload"])) for r in rows]


def new_node(
    kind: str,
    label: str,
    provenance: str,
    trust_level: Any,
    valid_from: str,
    valid_until: str = "",
    payload: dict | None = None,
) -> KnowledgeNode:
    return KnowledgeNode(
        id=_new_id(),
        kind=kind,
        label=label,
        provenance=provenance,
        trust_level=trust_level,
        valid_from=valid_from,
        valid_until=valid_until,
        payload=dict(payload or {}),
    )
