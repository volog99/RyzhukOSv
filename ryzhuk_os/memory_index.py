"""Safe derived index over Ryzhuk Code Memory contracts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .contracts.code_memory import CodePiece


@dataclass(frozen=True)
class MemoryMatch:
    ref: str
    text: str
    score: float


class MemoryIndex:
    """Search approved/tested memory metadata without exposing code or secrets."""

    def __init__(self, repository: Any):
        self.repository = repository

    def search(
        self, *, project_id: str = "", query: str = "", limit: int = 20
    ) -> list[MemoryMatch]:
        terms = {part.lower() for part in query.split() if len(part) >= 2}
        pieces = self.repository.list(CodePiece.CONTRACT_TYPE, project_id, "")
        matches: list[MemoryMatch] = []
        for piece in pieces:
            if piece.visibility not in {
                "owner_private",
                "ryzhuk_internal",
                "customer_safe",
            }:
                continue
            haystack = " ".join(
                (
                    piece.name,
                    piece.type,
                    piece.language,
                    piece.framework,
                    *piece.search_keys,
                    *piece.facet_tags,
                    *piece.domain_tags,
                    piece.when_to_use,
                    piece.when_not_to_use,
                )
            ).lower()
            hits = sum(term in haystack for term in terms) if terms else 0
            if terms and not hits:
                continue
            score = hits / len(terms) if terms else 1.0
            status_bonus = 0.1 if piece.status in {"tested", "approved"} else 0.0
            matches.append(
                MemoryMatch(
                    ref=f"memory://{
                        piece.piece_id}",
                    text=f"{
                        piece.name} [{
                        piece.type}] status={
                        piece.status}; use={
                            piece.when_to_use or 'unspecified'}",
                    score=min(1.0, score + status_bonus),
                )
            )
        matches.sort(key=lambda item: (-item.score, item.ref))
        return matches[: max(0, limit)]
