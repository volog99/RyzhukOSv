"""Facade del Project Brain: stato, scanning, claim, documenti e contesto."""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Iterable

from ryzhuk_os.artifact_store import ArtifactStore
from ryzhuk_os.contracts.project_card import ProjectCard, ProjectOrigin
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

_SLUG = re.compile(r"[^a-z0-9]+")


def _new_id(name: str, root: Path) -> str:
    slug = _SLUG.sub("-", name.lower()).strip("-")[:40] or "progetto"
    return slug + "-" + hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:8]


def _resolved(item: Path) -> Path:
    return Path(item).resolve(strict=False)


def _holds(folder: Path, blocked: Iterable[Path]) -> bool:
    """Vero se `folder` e' una cartella vietata, sta dentro una o ne contiene una."""
    for item in blocked:
        item = _resolved(item)
        if folder == item or item in folder.parents or folder in item.parents:
            return True
    return False


def _view(card: ProjectCard) -> dict:
    return {**card.to_dict(), "missing": not Path(card.root).is_dir()}


class ProjectIntelligenceService:
    """Facade del Project Brain. Con uno `store` l'elenco dei progetti e' persistente
    (tabella `projects`, PG2); senza, tutto resta in memoria come prima.
    `forbidden` da' le cartelle (i dati di Ryzhuk OS) che non diventano progetti e che
    la scansione non visita mai, anche dentro un progetto che le contiene."""

    def __init__(self, store: Any = None, forbidden: Callable[[], Iterable[Path]] = tuple) -> None:
        self._store = store  # tiene viva la connessione dell'archivio
        self._forbidden = forbidden
        self._archive = getattr(store, "project_archive", None)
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
            raise ProjectIntelligenceError("PI_FORBIDDEN", "project root must be a directory")
        self._projects[project_id] = {
            "id": project_id,
            "root": str(resolved),
            "readOnly": bool(read_only),
            "branch": branch,
            "inventory": [],
        }
        # L'archivio si scrive solo da add_folder, che applica i divieti (PG2).
        return self._projects[project_id]

    # -- archivio dei progetti (PG2) -------------------------------------------

    def projects(self, include_archived: bool = False) -> list[dict]:
        if self._archive is None:
            return []
        return [_view(card) for card in self._archive.cards(include_archived)]

    def add_folder(self, root: str, name: str = "", forbidden: Iterable[Path] = ()) -> dict:
        """Registra una cartella locale in sola lettura; la stessa cartella non si duplica."""
        archive = self._require_archive()
        text = str(root or "").strip()
        try:
            if not text:
                raise ValueError("vuota")
            resolved = Path(text).resolve(strict=True)
        except (OSError, ValueError) as exc:
            raise ProjectIntelligenceError("PI_VALIDATION", "cartella inesistente") from exc
        if not resolved.is_dir():
            raise ProjectIntelligenceError("PI_VALIDATION", "serve una cartella, non un file")
        if resolved == Path(resolved.anchor):
            raise ProjectIntelligenceError("PI_FORBIDDEN", "la radice del disco non e' un progetto")
        for item in (*forbidden, *self._forbidden()):
            blocked = Path(item).resolve(strict=False)
            if resolved == blocked or blocked in resolved.parents:
                raise ProjectIntelligenceError(
                    "PI_FORBIDDEN", "la cartella dei dati di Ryzhuk OS non e' un progetto"
                )
        same = [c for c in archive.cards(True) if Path(c.root) == resolved]
        if same:
            card = archive.save(replace(same[0], archived=False))
        else:
            label = str(name or "").strip() or resolved.name
            card = archive.save(
                ProjectCard(_new_id(label, resolved), label, ProjectOrigin.LOCAL, str(resolved))
            )
        self._remember(card)
        return _view(card)

    def resume(self, project_id: str) -> dict:
        """«Riprendi»: segna l'uso; la cartella deve esistere ancora."""
        card = self._card(project_id)
        if not Path(card.root).is_dir():
            raise ProjectIntelligenceError("PI_CONFLICT", "cartella mancante: usa «Ricollega»")
        if _holds(Path(card.root), self._forbidden()):
            raise ProjectIntelligenceError(
                "PI_FORBIDDEN",
                "la cartella contiene i dati di Ryzhuk OS (chiavi e token): resta in elenco e "
                "si scansiona, ma «Riprendi» non la imposta come cartella del progetto",
            )
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        card = self._require_archive().save(replace(card, last_used_at=now, archived=False))
        self._remember(card)
        return _view(card)

    def archive(self, project_id: str) -> dict:
        """«Archivia»: fuori dall'elenco attivo. Nessun file su disco viene toccato."""
        self._card(project_id)
        self._require_archive().archive(project_id)
        return _view(self._card(project_id))

    def _require_archive(self):
        if self._archive is None:
            raise ProjectIntelligenceError("PI_VALIDATION", "archivio dei progetti non disponibile")
        return self._archive

    def _card(self, project_id: str) -> ProjectCard:
        card = self._require_archive().get(str(project_id or ""))
        if card is None:
            raise ProjectIntelligenceError("PI_NOT_FOUND", "progetto sconosciuto")
        return card

    def _remember(self, card: ProjectCard) -> dict:
        known = self._projects.get(card.project_id)
        if known is None or known["root"] != card.root:
            known = self._projects[card.project_id] = {
                "id": card.project_id,
                "root": card.root,
                "readOnly": True,
                "branch": card.work_branch or "main",
                "inventory": [],
            }
        return known

    def scan(self, project_id: str) -> dict:
        project = self._project(project_id)
        root = Path(project["root"])
        if any(root == f or f in root.parents for f in map(_resolved, self._forbidden())):
            raise ProjectIntelligenceError(
                "PI_FORBIDDEN", "la cartella dei dati di Ryzhuk OS non si scansiona"
            )
        try:
            report = self.scanner.report(Path(project["root"]), self._forbidden())
        except OSError as exc:
            raise ProjectIntelligenceError(
                "PI_CONFLICT", "cartella mancante: usa «Ricollega»"
            ) from exc
        inventory = report.entries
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
            "partial": report.partial,
        }

    def add_entity(self, entity: KnowledgeEntity) -> dict:
        self._project(entity.project_id)
        self._entities[entity.entity_id] = entity
        return entity.to_dict()

    def link(self, relation: KnowledgeRelation) -> dict:
        self._project(relation.project_id)
        if relation.source_id not in self._entities or relation.target_id not in self._entities:
            raise ProjectIntelligenceError("PI_VALIDATION", "relations require known entities")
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
            raise ProjectIntelligenceError("PI_CONFLICT", "duplicate knowledge relation")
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
            and any(path in str(entity.metadata) or path == entity.label for path in change.paths)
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
            raise ProjectIntelligenceError("PI_VALIDATION", "context budget must be positive")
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
        if project is None and self._archive is not None:
            card = self._archive.get(project_id)
            project = self._remember(card) if card is not None else None
        if project is None:
            raise ProjectIntelligenceError("PI_VALIDATION", "unknown project: " + project_id)
        return project
