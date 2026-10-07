"""Facade del Project Brain: stato, scanning, claim, documenti e contesto."""

from __future__ import annotations

from pathlib import Path

from ryzhuk_os.artifact_store import ArtifactStore
from ryzhuk_os.guardrails import redact

from .contracts import (
    ChangeSet,
    EvidenceRef,
    KnowledgeClaim,
    KnowledgeEntity,
    KnowledgeRelation,
    ProjectIntelligenceError,
)
from .discovery import ProjectScanner
from .documents import DocumentTransactionEngine


class ProjectIntelligenceService:
    def __init__(self) -> None:
        self.scanner = ProjectScanner()
        self.documents = DocumentTransactionEngine()
        self.evidence = ArtifactStore()
        self._projects: dict[str, dict] = {}
        self._entities: dict[str, KnowledgeEntity] = {}
        self._relations: dict[str, KnowledgeRelation] = {}
        self._claims: dict[str, KnowledgeClaim] = {}
        self._invalidations: dict[str, tuple[str, ...]] = {}

    def connect(
        self, project_id: str, root: str, read_only: bool = True, branch: str = "main"
    ) -> dict:
        resolved = Path(root).resolve(strict=True)
        if not resolved.is_dir():
            raise ProjectIntelligenceError(
                "PI_FORBIDDEN", "project root must be a directory"
            )
        self._projects[project_id] = {
            "id": project_id,
            "root": str(resolved),
            "readOnly": bool(read_only),
            "branch": branch,
            "inventory": [],
        }
        return self._projects[project_id]

    def scan(self, project_id: str) -> dict:
        project = self._project(project_id)
        inventory = self.scanner.scan(Path(project["root"]))
        project["inventory"] = [
            {
                "path": item.path,
                "size": item.size,
                "status": item.status,
                "reason": item.reason,
            }
            for item in inventory
        ]
        # Un file divenuto segreto viene eliminato immediatamente da tutti i
        # candidati.
        excluded = {item.path for item in inventory if item.status == "excluded"}
        self._claims = {
            key: claim
            for key, claim in self._claims.items()
            if not any(path in claim.statement for path in excluded)
        }
        return {
            "project": project_id,
            "included": sum(item.status == "included" for item in inventory),
            "excluded": sum(item.status == "excluded" for item in inventory),
            "entries": project["inventory"],
        }

    def add_entity(self, entity: KnowledgeEntity) -> dict:
        self._project(entity.project_id)
        self._entities[entity.entity_id] = entity
        return entity.to_dict()

    def link(self, relation: KnowledgeRelation) -> dict:
        self._project(relation.project_id)
        if (
            relation.source_id not in self._entities
            or relation.target_id not in self._entities
        ):
            raise ProjectIntelligenceError(
                "PI_VALIDATION", "relations require known entities"
            )
        if any(
            (r.project_id, r.source_id, r.target_id, r.relation, r.branch)
            == (
                relation.project_id,
                relation.source_id,
                relation.target_id,
                relation.relation,
                relation.branch,
            )
            for r in self._relations.values()
        ):
            raise ProjectIntelligenceError(
                "PI_CONFLICT", "duplicate knowledge relation"
            )
        self._relations[relation.relation_id] = relation
        return relation.to_dict()

    def record_claim(self, claim: KnowledgeClaim) -> dict:
        self._project(claim.project_id)
        self._claims[claim.claim_id] = claim
        return claim.to_dict()

    def add_evidence(self, data: bytes, kind: str, source: str = "") -> EvidenceRef:
        digest = self.evidence.put(data)
        return EvidenceRef("evidence-" + digest[:16], digest, kind, source)

    def invalidate(self, change: ChangeSet) -> dict:
        self._project(change.project_id)
        affected = sorted(
            entity.entity_id
            for entity in self._entities.values()
            if entity.project_id == change.project_id
            and any(
                path in str(entity.metadata) or path == entity.label
                for path in change.paths
            )
        )
        self._invalidations[change.change_id] = tuple(affected)
        return {
            "changeSet": change.to_dict(),
            "fingerprint": change.fingerprint(),
            "affectedEntityIds": affected,
        }

    def compile_context(
        self, project_id: str, budget_tokens: int = 1200, branch: str = "main"
    ) -> dict:
        self._project(project_id)
        if budget_tokens <= 0:
            raise ProjectIntelligenceError(
                "PI_VALIDATION", "context budget must be positive"
            )
        candidates = [
            claim
            for claim in self._claims.values()
            if claim.project_id == project_id
            and claim.branch == branch
            and claim.status not in {"stale", "rejected"}
        ]
        candidates.sort(
            key=lambda c: (c.status == "verified", c.confidence, c.observed_at),
            reverse=True,
        )
        included, used = [], 0
        for claim in candidates:
            text = redact(claim.statement)
            cost = max(1, len(text) // 4)
            if used + cost > budget_tokens:
                continue
            included.append(
                {
                    "claimId": claim.claim_id,
                    "statement": text,
                    "status": claim.status,
                    "evidence": [e.to_dict() for e in claim.evidence],
                }
            )
            used += cost
        return {
            "projectId": project_id,
            "branch": branch,
            "budgetTokens": budget_tokens,
            "usedTokens": used,
            "claims": included,
            "limitations": "Solo claim con scope di branch e senza file esclusi.",
        }

    def state(self) -> dict:
        return {
            "projects": list(self._projects.values()),
            "entities": [x.to_dict() for x in self._entities.values()],
            "relations": [x.to_dict() for x in self._relations.values()],
            "claims": [x.to_dict() for x in self._claims.values()],
            "capabilities": {
                "discovery": "ready",
                "documents": "ready",
                "context": "ready",
                "runtimeVerification": "unavailable",
            },
        }

    def _project(self, project_id: str) -> dict:
        project = self._projects.get(project_id)
        if project is None:
            raise ProjectIntelligenceError(
                "PI_VALIDATION", "unknown project: " + project_id
            )
        return project
