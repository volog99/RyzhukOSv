"""Deterministic, model-agnostic knowledge extraction contracts."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
from typing import Protocol
from .knowledge_memory import KnowledgeEntity, KnowledgeRelation, LocalKnowledgeMemory

@dataclass(frozen=True)
class ExtractionInput:
    source_ref: str
    content: str
    project_id: str
    episode_id: str

@dataclass(frozen=True)
class ExtractionResult:
    entities: tuple[KnowledgeEntity, ...] = ()
    relations: tuple[KnowledgeRelation, ...] = ()
    facts: tuple[str, ...] = ()
    source_sha256: str = ""

class KnowledgeExtractor(Protocol):
    def extract(self, source: ExtractionInput) -> ExtractionResult: ...

class DeterministicKnowledgeExtractor:
    """Safe baseline: no model and no external network."""
    def extract(self, source: ExtractionInput) -> ExtractionResult:
        return ExtractionResult(
            source_sha256=hashlib.sha256(source.content.encode("utf-8")).hexdigest()
        )

class KnowledgeIngestionPipeline:
    """Persist provenance and validated derived knowledge locally."""
    def __init__(self, memory: LocalKnowledgeMemory, extractor: KnowledgeExtractor) -> None:
        self.memory = memory
        self.extractor = extractor

    def ingest(self, source: ExtractionInput) -> ExtractionResult:
        result = self.extractor.extract(source)
        self.memory.add_episode(
            episode_id=source.episode_id,
            source_ref=source.source_ref,
            content=source.content,
            metadata={"project_id": source.project_id, "source_sha256": result.source_sha256},
        )
        for entity in result.entities:
            self.memory.upsert_entity(entity)
        for relation in result.relations:
            self.memory.upsert_relation(relation)
        return result

__all__ = [
    "DeterministicKnowledgeExtractor", "ExtractionInput", "ExtractionResult",
    "KnowledgeExtractor", "KnowledgeIngestionPipeline",
]

# Model-backed extraction is kept in a separate module so the deterministic
# baseline remains dependency-free and safe by default.
