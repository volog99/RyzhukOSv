"""Local knowledge/memory boundary for Ryzhuk-native simulations."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class KnowledgeEntity:
    entity_id: str
    name: str
    entity_type: str
    summary: str = ""
    properties: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class KnowledgeRelation:
    relation_id: str
    source_id: str
    target_id: str
    relation_type: str
    fact: str = ""
    properties: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class KnowledgeEpisode:
    episode_id: str
    source_ref: str
    content: str
    content_sha256: str
    created_at: str
    metadata: Mapping[str, Any] = field(default_factory=dict)


class LocalKnowledgeMemory:
    """SQLite-backed local graph, memory and provenance store."""

    def __init__(self, path: str | Path = ":memory:") -> None:
        self._db = sqlite3.connect(str(path))
        self._db.row_factory = sqlite3.Row
        self._db.executescript("""
        CREATE TABLE IF NOT EXISTS episodes (
          episode_id TEXT PRIMARY KEY, source_ref TEXT NOT NULL,
          content TEXT NOT NULL, content_sha256 TEXT NOT NULL,
          created_at TEXT NOT NULL, metadata_json TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS entities (
          entity_id TEXT PRIMARY KEY, name TEXT NOT NULL,
          entity_type TEXT NOT NULL, summary TEXT NOT NULL,
          properties_json TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS relations (
          relation_id TEXT PRIMARY KEY, source_id TEXT NOT NULL,
          target_id TEXT NOT NULL, relation_type TEXT NOT NULL,
          fact TEXT NOT NULL, properties_json TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_entities_name ON entities(name);
        CREATE INDEX IF NOT EXISTS idx_rel_source ON relations(source_id);
        CREATE INDEX IF NOT EXISTS idx_rel_target ON relations(target_id);
        """)
        self._db.commit()

    def add_episode(
        self,
        *,
        episode_id: str,
        source_ref: str,
        content: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> KnowledgeEpisode:
        episode = KnowledgeEpisode(
            episode_id,
            source_ref,
            content,
            hashlib.sha256(content.encode("utf-8")).hexdigest(),
            _now(),
            dict(metadata or {}),
        )
        self._db.execute(
            "INSERT OR REPLACE INTO episodes VALUES (?, ?, ?, ?, ?, ?)",
            (
                episode.episode_id,
                episode.source_ref,
                episode.content,
                episode.content_sha256,
                episode.created_at,
                json.dumps(episode.metadata, sort_keys=True),
            ),
        )
        self._db.commit()
        return episode

    def upsert_entity(self, entity: KnowledgeEntity) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO entities VALUES (?, ?, ?, ?, ?)",
            (
                entity.entity_id,
                entity.name,
                entity.entity_type,
                entity.summary,
                json.dumps(entity.properties, sort_keys=True),
            ),
        )
        self._db.commit()

    def upsert_relation(self, relation: KnowledgeRelation) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO relations VALUES (?, ?, ?, ?, ?, ?)",
            (
                relation.relation_id,
                relation.source_id,
                relation.target_id,
                relation.relation_type,
                relation.fact,
                json.dumps(relation.properties, sort_keys=True),
            ),
        )
        self._db.commit()

    def export_graph(self, *, include_source_content: bool = False) -> Mapping[str, Any]:
        entities = [
            dict(row) for row in self._db.execute("SELECT * FROM entities ORDER BY entity_id")
        ]
        relations = [
            dict(row) for row in self._db.execute("SELECT * FROM relations ORDER BY relation_id")
        ]
        episodes = []
        for row in self._db.execute("SELECT * FROM episodes ORDER BY episode_id"):
            item = dict(row)
            if not include_source_content:
                item.pop("content", None)
            episodes.append(item)
        return {
            "entities": entities,
            "relations": relations,
            "episodes": episodes,
            "source_policy": "include_source_content" if include_source_content else "derived_only",
        }

    def close(self) -> None:
        self._db.close()


__all__ = ["KnowledgeEntity", "KnowledgeEpisode", "KnowledgeRelation", "LocalKnowledgeMemory"]
