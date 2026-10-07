"""Graph Engineering primitives for durable agent workflows.

The graph is derived from Work Orders and kept deterministic: vertices are work
orders and directed edges mean "must complete before".  It provides validation,
topological execution layers, critical-path analysis and impact queries without
creating a second source of truth.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .work_orders import WorkOrder, WorkOrderEngine


class GraphError(ValueError):
    pass


@dataclass(frozen=True)
class GraphNode:
    work_order_id: str
    state: str
    dependencies: tuple[str, ...]


@dataclass(frozen=True)
class GraphLayer:
    index: int
    work_order_ids: tuple[str, ...]


@dataclass(frozen=True)
class WorkflowGraph:
    project_id: str
    nodes: tuple[GraphNode, ...]
    revision: int = 0

    @property
    def node_ids(self) -> frozenset[str]:
        return frozenset(node.work_order_id for node in self.nodes)

    @property
    def edges(self) -> tuple[tuple[str, str], ...]:
        return tuple(
            (dependency, node.work_order_id)
            for node in self.nodes
            for dependency in node.dependencies
        )

    def dependencies_of(self, work_order_id: str) -> tuple[str, ...]:
        return self._node(work_order_id).dependencies

    def dependents_of(self, work_order_id: str) -> tuple[str, ...]:
        return tuple(
            node.work_order_id
            for node in self.nodes
            if work_order_id in node.dependencies
        )

    def topological_layers(self) -> tuple[GraphLayer, ...]:
        remaining = {node.work_order_id: set(node.dependencies) for node in self.nodes}
        layers: list[GraphLayer] = []
        while remaining:
            ready = tuple(sorted(node_id for node_id, deps in remaining.items() if not deps))
            if not ready:
                raise GraphError("workflow graph contains a dependency cycle")
            layers.append(GraphLayer(len(layers), ready))
            for node_id in ready:
                remaining.pop(node_id)
            for deps in remaining.values():
                deps.difference_update(ready)
        return tuple(layers)

    def critical_path(self) -> tuple[str, ...]:
        layers = self.topological_layers()
        depth: dict[str, tuple[int, tuple[str, ...]]] = {}
        for layer in layers:
            for node_id in layer.work_order_ids:
                parents = [
                    depth[parent] for parent in self.dependencies_of(node_id) if parent in depth
                ]
                if not parents:
                    depth[node_id] = (1, (node_id,))
                else:
                    best = max(parents, key=lambda item: (item[0], item[1]))
                    depth[node_id] = (best[0] + 1, best[1] + (node_id,))
        return max(depth.values(), key=lambda item: (item[0], item[1]))[1] if depth else ()

    def _node(self, work_order_id: str) -> GraphNode:
        for node in self.nodes:
            if node.work_order_id == work_order_id:
                return node
        raise GraphError("unknown graph node: " + work_order_id)


class GraphEngineer:
    """Builds and validates workflow graphs from the canonical Work Order store."""

    def __init__(self, work_orders: WorkOrderEngine):
        self.work_orders = work_orders

    def build(self, project_id: str) -> WorkflowGraph:
        orders = self.work_orders.list(project_id)
        ids = {order.id for order in orders}
        nodes = tuple(
            GraphNode(order.id, order.state, tuple(order.dependencies))
            for order in sorted(orders, key=lambda item: item.id)
        )
        for node in nodes:
            missing = set(node.dependencies) - ids
            if missing:
                raise GraphError(
                    f"{node.work_order_id} references missing nodes: {', '.join(sorted(missing))}"
                )
        graph = WorkflowGraph(project_id, nodes)
        graph.topological_layers()
        return graph

    @staticmethod
    def validate_dependencies(
        dependencies: Iterable[str], *, self_id: str = ""
    ) -> tuple[str, ...]:
        values = tuple(dict.fromkeys(value for value in dependencies if value))
        if self_id and self_id in values:
            raise GraphError("a work order cannot depend on itself")
        return values

    def impact(self, project_id: str, work_order_id: str) -> tuple[str, ...]:
        graph = self.build(project_id)
        seen: set[str] = set()
        frontier = [work_order_id]
        while frontier:
            current = frontier.pop()
            for dependent in graph.dependents_of(current):
                if dependent not in seen:
                    seen.add(dependent)
                    frontier.append(dependent)
        return tuple(sorted(seen))


__all__ = [
    "GraphEngineer",
    "GraphError",
    "GraphLayer",
    "GraphNode",
    "WorkflowGraph",
]
