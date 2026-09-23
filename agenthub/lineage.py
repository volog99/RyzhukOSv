"""Il grafo di lineage: evento → record → dataset → esperimento → adapter → modello (Task D9).

Ogni derivato è collegato alle sue sorgenti; si può risalire da un modello fino
agli eventi originari.
"""

from __future__ import annotations


class LineageGraph:
    def __init__(self) -> None:
        self._edges: dict[str, list[tuple[str, str]]] = {}

    def link(self, child: str, parent: str, kind: str) -> None:
        self._edges.setdefault(child, []).append((parent, kind))

    def parents(self, node_id: str) -> tuple[tuple[str, str], ...]:
        return tuple(self._edges.get(node_id, ()))

    def node_count(self) -> int:
        return len(self._edges)

    def ancestors(self, node_id: str) -> list[str]:
        """Tutti i nodi a monte, in ordine di scoperta."""
        seen: list[str] = []
        stack = [node_id]
        while stack:
            current = stack.pop()
            for parent, _ in self._edges.get(current, []):
                if parent not in seen:
                    seen.append(parent)
                    stack.append(parent)
        return seen

    def reaches(self, start: str, end: str) -> bool:
        """start discende da end (end è a monte di start)."""
        return end in self.ancestors(start)
