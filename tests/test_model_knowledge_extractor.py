from dataclasses import dataclass

from ryzhuk_os.knowledge_extraction import ExtractionInput
from ryzhuk_os.model_gateway import Gateway
from ryzhuk_os.model_knowledge_extractor import ModelKnowledgeExtractor


@dataclass
class Response:
    summary: str


class FakeExecutor:
    def __init__(self, summary):
        self.summary = summary
        self.prompt = None

    def execute(self, *, prompt, routing):
        self.prompt = prompt
        return Response(self.summary)


def source():
    return ExtractionInput("doc://one", "Alice founded Acme and works there.", "p1", "ep1")


def test_model_extractor_validates_and_maps_graph():
    executor = FakeExecutor(
        '{"entities":[{"id":"alice","name":"Alice","type":"person"},{"id":"acme","name":"Acme","type":"company"}],"relations":[{"id":"r1","source":"alice","target":"acme","type":"works_at","fact":"Alice works at Acme"}],"facts":["Alice founded Acme."]}'
    )
    extractor = ModelKnowledgeExtractor(
        gateway=Gateway(environ={"OPENAI_API_KEY": "test"}), executor=executor
    )
    result = extractor.extract(source())
    assert {x.entity_id for x in result.entities} == {"alice", "acme"}
    assert result.relations[0].source_id == "alice"
    assert result.facts == ("Alice founded Acme.",)
    assert "Alice founded Acme" in executor.prompt.task_prompt
    assert "AUTHORIZED TOOLS" not in executor.prompt.task_prompt


def test_model_extractor_rejects_unknown_relation_endpoint():
    executor = FakeExecutor(
        '{"entities":[{"id":"alice","name":"Alice","type":"person"}],"relations":[{"id":"r1","source":"alice","target":"ghost","type":"knows"}],"facts":[]}'
    )
    extractor = ModelKnowledgeExtractor(
        gateway=Gateway(environ={"OPENAI_API_KEY": "test"}), executor=executor
    )
    try:
        extractor.extract(source())
    except ValueError as exc:
        assert "undeclared entity" in str(exc)
    else:
        raise AssertionError("expected undeclared relation endpoint to be rejected")


def test_model_extractor_rejects_non_json():
    executor = FakeExecutor("not json")
    extractor = ModelKnowledgeExtractor(
        gateway=Gateway(environ={"OPENAI_API_KEY": "test"}), executor=executor
    )
    try:
        extractor.extract(source())
    except ValueError as exc:
        assert "must return JSON" in str(exc)
    else:
        raise AssertionError("expected invalid JSON to be rejected")
