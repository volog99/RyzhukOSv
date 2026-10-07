"""Grafo percettivo: non si clicca un nodo stantio o senza evidenza."""

from __future__ import annotations

from dataclasses import dataclass, replace

from ryzhuk_os.contracts.common import ContractValidationError


@dataclass(frozen=True)
class PerceptionNode:
    id: str
    role: str
    frame: str
    revision: int
    visible: bool = True
    actionable: bool = True
    confidence: float = 1.0


class PerceptionGraph:
    def __init__(self) -> None:
        self._nodes: dict[str, PerceptionNode] = {}

    def observe(self, node: PerceptionNode) -> PerceptionNode:
        if not 0 <= node.confidence <= 1:
            raise ContractValidationError("perception confidence must be bounded")
        self._nodes[node.id] = node
        return node

    def invalidate(self, node_id: str) -> None:
        node = self._nodes[node_id]
        self._nodes[node_id] = replace(
            node, revision=node.revision + 1, actionable=False
        )

    def require_actionable(
        self, node_id: str, observed_revision: int
    ) -> PerceptionNode:
        node = self._nodes.get(node_id)
        if (
            node is None
            or node.revision != observed_revision
            or not node.visible
            or not node.actionable
            or node.confidence < 0.75
        ):
            raise ContractValidationError("perception node is stale or not actionable")
        return node
