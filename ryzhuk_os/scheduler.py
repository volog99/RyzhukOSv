"""Dependency-aware mission scheduler for Ryzhuk OS.

The scheduler decides when a work order is runnable. Execution is delegated to
the execution engine, keeping scheduling independent from model/provider calls.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .work_orders import TERMINAL_STATES, WorkOrder, WorkOrderEngine


class ScheduleState(str, Enum):
    BLOCKED = "blocked"
    RUNNABLE = "runnable"
    ACTIVE = "active"
    TERMINAL = "terminal"


@dataclass(frozen=True)
class ScheduleItem:
    work_order_id: str
    state: ScheduleState
    dependencies: tuple[str, ...] = ()
    reason: str = ""


@dataclass(frozen=True)
class ScheduleBatch:
    items: tuple[ScheduleItem, ...]
    capacity: int

    @property
    def runnable(self) -> tuple[str, ...]:
        return tuple(x.work_order_id for x in self.items if x.state is ScheduleState.RUNNABLE)


class DependencyScheduler:
    """Computes a deterministic runnable frontier from durable work orders."""

    def __init__(self, work_orders: WorkOrderEngine, *, max_parallel: int = 4):
        if max_parallel < 1:
            raise ValueError("max_parallel must be positive")
        self.work_orders = work_orders
        self.max_parallel = max_parallel
        self._active: set[str] = set()

    def acquire(self, work_order_id: str) -> bool:
        if work_order_id in self._active or len(self._active) >= self.max_parallel:
            return False
        order = self.work_orders.get(work_order_id)
        if not self.is_runnable(order):
            return False
        self._active.add(work_order_id)
        return True

    def release(self, work_order_id: str) -> None:
        self._active.discard(work_order_id)

    def active(self) -> tuple[str, ...]:
        return tuple(sorted(self._active))

    def snapshot(self, project_id: str = "") -> ScheduleBatch:
        orders = self.work_orders.list(project_id)
        items = tuple(self._classify(order) for order in orders)
        capacity = max(0, self.max_parallel - len(self._active))
        chosen = {x.work_order_id for x in items if x.state is ScheduleState.RUNNABLE}
        if len(chosen) > capacity:
            chosen = set(sorted(chosen)[:capacity])
        bounded = tuple(
            item
            if item.state is not ScheduleState.RUNNABLE or item.work_order_id in chosen
            else ScheduleItem(
                item.work_order_id,
                ScheduleState.BLOCKED,
                item.dependencies,
                "scheduler capacity reached",
            )
            for item in items
        )
        return ScheduleBatch(bounded, capacity)

    def is_runnable(self, order: WorkOrder) -> bool:
        if order.id in self._active or order.state not in {"ready", "assigned"}:
            return False
        return all(self.work_orders.get(dep).state == "completed" for dep in order.dependencies)

    def _classify(self, order: WorkOrder) -> ScheduleItem:
        if order.state in TERMINAL_STATES:
            return ScheduleItem(order.id, ScheduleState.TERMINAL, order.dependencies, order.state)
        if order.id in self._active:
            return ScheduleItem(
                order.id, ScheduleState.ACTIVE, order.dependencies, "already leased"
            )
        if self.is_runnable(order):
            return ScheduleItem(
                order.id, ScheduleState.RUNNABLE, order.dependencies, "dependencies satisfied"
            )
        return ScheduleItem(
            order.id,
            ScheduleState.BLOCKED,
            order.dependencies,
            "waiting for dependencies or assignment",
        )


__all__ = ["DependencyScheduler", "ScheduleBatch", "ScheduleItem", "ScheduleState"]
