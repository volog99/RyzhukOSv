from pathlib import Path

import pytest

from ryzhuk_os.project_intelligence.contracts import (
    ChangeSet,
    KnowledgeClaim,
    KnowledgeEntity,
    KnowledgeRelation,
    ProjectIntelligenceError,
)
from ryzhuk_os.project_intelligence.documents import DocumentTransactionEngine
from ryzhuk_os.project_intelligence.service import ProjectIntelligenceService


def test_verified_claim_needs_evidence():
    with pytest.raises(ProjectIntelligenceError, match="evidence"):
        KnowledgeClaim("c", "p", "fact", "verified")


def test_scan_excludes_secrets_before_indexing(tmp_path: Path):
    (tmp_path / "clean.py").write_text("x = 1")
    (tmp_path / "settings.py").write_text("API_KEY=verysecretvalue")
    (tmp_path / ".env").write_text("API_KEY=verysecretvalue")
    service = ProjectIntelligenceService()
    service.connect("p", str(tmp_path))
    result = service.scan("p")
    assert result["included"] == 1
    reasons = {row["path"]: row["reason"] for row in result["entries"]}
    assert reasons["settings.py"] == "potential secret"
    # PG2: un file sensibile per nome si esclude prima di leggerlo.
    assert reasons[".env"] == "sensitive file"


def test_relations_require_entities_and_are_not_duplicated(tmp_path: Path):
    service = ProjectIntelligenceService()
    service.connect("p", str(tmp_path))
    service.add_entity(KnowledgeEntity("a", "p", "module", "a"))
    service.add_entity(KnowledgeEntity("b", "p", "module", "b"))
    relation = KnowledgeRelation("r", "p", "a", "b", "imports")
    service.link(relation)
    with pytest.raises(ProjectIntelligenceError, match="duplicate"):
        service.link(KnowledgeRelation("r2", "p", "a", "b", "imports"))


def test_document_section_conflict_and_rollback():
    engine = DocumentTransactionEngine()
    engine.create("d", {"architecture": "v1", "notes": "keep"})
    updated = engine.patch("d", 1, {"architecture": "v2"})
    assert updated.sections["notes"] == "keep"
    with pytest.raises(ProjectIntelligenceError, match="stale"):
        engine.patch("d", 1, {"architecture": "lost"})
    assert engine.rollback("d", 1).sections["architecture"] == "v1"


def test_context_obeys_budget_and_change_is_deterministic(tmp_path: Path):
    service = ProjectIntelligenceService()
    service.connect("p", str(tmp_path))
    evidence = service.add_evidence(b"passing test", "test")
    service.record_claim(
        KnowledgeClaim("c", "p", "a fact " * 20, "verified", confidence=1, evidence=(evidence,))
    )
    assert service.compile_context("p", 1)["usedTokens"] == 0
    change = ChangeSet("p", "change", ("src/a.py",))
    assert change.fingerprint() == change.fingerprint()
