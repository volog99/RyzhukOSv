"""Ryzhuk-native simulation dataset boundary."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .knowledge_memory import LocalKnowledgeMemory


@dataclass(frozen=True)
class SimulationDataset:
    project_id: str
    graph_id: str
    payload: Mapping[str, Any]
    includes_source_content: bool = False


class RyzhukSimulationDatasetBuilder:
    """Build minimal simulation inputs without exporting source bodies by default."""

    def __init__(self, memory: LocalKnowledgeMemory) -> None:
        self.memory = memory

    def build(
        self, *, project_id: str, graph_id: str, include_source_content: bool = False
    ) -> SimulationDataset:
        return SimulationDataset(
            project_id=project_id,
            graph_id=graph_id,
            payload=self.memory.export_graph(include_source_content=include_source_content),
            includes_source_content=include_source_content,
        )


__all__ = ["RyzhukSimulationDatasetBuilder", "SimulationDataset"]
