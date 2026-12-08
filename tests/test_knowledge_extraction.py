from ryzhuk_os.knowledge_extraction import (
    DeterministicKnowledgeExtractor,
    ExtractionInput,
    KnowledgeIngestionPipeline,
)
from ryzhuk_os.knowledge_memory import LocalKnowledgeMemory


def test_ingestion_keeps_source_and_provenance_local():
    memory = LocalKnowledgeMemory()
    pipeline = KnowledgeIngestionPipeline(memory, DeterministicKnowledgeExtractor())
    result = pipeline.ingest(
        ExtractionInput("docs/a.txt", "Acme competes with Example", "p1", "ep1")
    )
    assert result.source_sha256
    exported = memory.export_graph()
    assert exported["episodes"][0]["source_ref"] == "docs/a.txt"
    assert "content" not in exported["episodes"][0]
