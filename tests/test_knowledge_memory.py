from ryzhuk_os.knowledge_memory import KnowledgeEntity, KnowledgeRelation, LocalKnowledgeMemory
from ryzhuk_os.mirofish_native import RyzhukSimulationDatasetBuilder


def test_export_excludes_source_content_by_default():
    memory = LocalKnowledgeMemory()
    memory.add_episode(episode_id="ep-1", source_ref="docs/report.pdf", content="private source")
    memory.upsert_entity(KnowledgeEntity("e-1", "Acme", "Company", "Example"))
    memory.upsert_relation(KnowledgeRelation("r-1", "e-1", "e-1", "mentions", "self"))
    dataset = RyzhukSimulationDatasetBuilder(memory).build(project_id="p-1", graph_id="g-1")
    assert dataset.includes_source_content is False
    assert dataset.payload["episodes"][0]["content_sha256"]
    assert "content" not in dataset.payload["episodes"][0]


def test_source_content_requires_explicit_opt_in():
    memory = LocalKnowledgeMemory()
    memory.add_episode(episode_id="ep-1", source_ref="docs/report.pdf", content="private source")
    dataset = RyzhukSimulationDatasetBuilder(memory).build(
        project_id="p-1", graph_id="g-1", include_source_content=True
    )
    assert dataset.includes_source_content is True
    assert dataset.payload["episodes"][0]["content"] == "private source"
