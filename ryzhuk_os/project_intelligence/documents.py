"""Markdown a sezioni: revisioni ottimistiche, anteprima e rollback."""

from __future__ import annotations

from dataclasses import dataclass

from .contracts import ProjectIntelligenceError


@dataclass(frozen=True)
class DocumentRevision:
    document_id: str
    revision: int
    sections: dict[str, str]


class DocumentTransactionEngine:
    def __init__(self) -> None:
        self._history: dict[str, list[DocumentRevision]] = {}

    def create(self, document_id: str, sections: dict[str, str]) -> DocumentRevision:
        if document_id in self._history:
            return self.current(document_id)
        revision = DocumentRevision(document_id, 1, dict(sections))
        self._history[document_id] = [revision]
        return revision

    def current(self, document_id: str) -> DocumentRevision:
        try:
            return self._history[document_id][-1]
        except KeyError as exc:
            raise ProjectIntelligenceError(
                "PI_VALIDATION", "unknown document: " + document_id
            ) from exc

    def patch(
        self, document_id: str, expected_revision: int, updates: dict[str, str]
    ) -> DocumentRevision:
        current = self.current(document_id)
        if current.revision != expected_revision:
            raise ProjectIntelligenceError(
                "PI_STALE_REVISION", "document revision is stale"
            )
        if not updates or any(
            not key or not isinstance(value, str) for key, value in updates.items()
        ):
            raise ProjectIntelligenceError(
                "PI_VALIDATION", "document patch must contain named text sections"
            )
        next_sections = {**current.sections, **updates}
        revision = DocumentRevision(document_id, current.revision + 1, next_sections)
        self._history[document_id].append(revision)
        return revision

    def rollback(self, document_id: str, revision: int) -> DocumentRevision:
        for item in self._history.get(document_id, []):
            if item.revision == revision:
                restored = DocumentRevision(
                    document_id,
                    self.current(document_id).revision + 1,
                    dict(item.sections),
                )
                self._history[document_id].append(restored)
                return restored
        raise ProjectIntelligenceError("PI_VALIDATION", "unknown document revision")
