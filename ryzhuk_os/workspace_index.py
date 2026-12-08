"""Agent workspace context index."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class WorkspaceMatch:
    ref: str
    text: str
    score: float


class WorkspaceIndex:
    """Derived, agent/project-scoped search over AgentWorkspace snapshots."""

    def __init__(self, workspace: Any):
        self.workspace = workspace

    def search(
        self, *, agent_id: str, project_id: str, query: str, limit: int = 20
    ) -> list[WorkspaceMatch]:
        snapshot = self.workspace.snapshot(project_id=project_id)
        terms = {part.lower() for part in query.split() if len(part) >= 2}
        candidates: list[WorkspaceMatch] = []
        for section, values in self._sections(snapshot).items():
            for value in values:
                text = str(value)
                hits = sum(term in text.lower() for term in terms)
                if hits:
                    candidates.append(
                        WorkspaceMatch(
                            ref=f"workspace://{project_id}/{section}",
                            text=f"{section}: {text}",
                            score=hits / max(1, len(terms)),
                        )
                    )
        candidates.sort(key=lambda item: (-item.score, item.ref, item.text))
        return candidates[: max(0, limit)]

    @staticmethod
    def _sections(snapshot: Any) -> dict[str, list[Any]]:
        data = (
            snapshot.__dict__
            if hasattr(snapshot, "__dict__")
            else snapshot
            if isinstance(snapshot, dict)
            else {}
        )
        result: dict[str, list[Any]] = {}
        for key, value in data.items():
            if key.startswith("_"):
                continue
            if isinstance(value, (list, tuple, set)):
                result[key] = list(value)
            elif value not in (None, "", False):
                result[key] = [value]
        return result
