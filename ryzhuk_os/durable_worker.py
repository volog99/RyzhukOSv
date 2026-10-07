"""Worker durevole: heartbeat, esecuzione e recovery automatica della coda."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .agent_lifecycle import AgentLifecycle
from .agent_recovery import AgentRecovery, RecoveryReport


@dataclass(frozen=True)
class WorkerResult:
    work_order_id: str
    queue_item_id: str
    status: str
    error: str = ""


class DurableWorker:
    """Prende lavoro dalla coda, mantiene il lease vivo e libera/reinserisce il lavoro in modo governato."""

    def __init__(
        self,
        lifecycle: AgentLifecycle,
        workflow_store: Any,
        execution: Any,
        *,
        agent_id: str,
        role: str = "worker",
        queue_timeout: float = 60.0,
    ) -> None:
        self.lifecycle = lifecycle
        self.workflow_store = workflow_store
        self.execution = execution
        self.agent_id = agent_id
        self.role = role
        self.queue_timeout = queue_timeout

    def register(self, *, now: float) -> None:
        try:
            self.lifecycle.register(self.agent_id, self.role, now=now)
        except Exception as exc:
            if "already registered" not in str(exc):
                raise

    def heartbeat(self, *, now: float, health: str = "healthy", detail: str = ""):
        return self.lifecycle.heartbeat(
            self.agent_id, now=now, health=health, detail=detail
        )

    def tick(
        self,
        *,
        now: float,
        adapter_factory: Callable[[Any], Any],
        transient: bool = False,
    ) -> WorkerResult | None:
        self.lifecycle.sweep(now=now)
        if not self.lifecycle.can_accept(self.agent_id, now=now):
            return None
        item = self.workflow_store.dequeue()
        if item is None:
            return None
        self.lifecycle.claim(self.agent_id, item.work_order_id, now=now)
        self.workflow_store.heartbeat(item.id)
        try:
            adapter = adapter_factory(item)
            self.execution.execute(item.work_order_id, adapter, transient=transient)
            self.workflow_store.complete(item.id)
            self.lifecycle.release(self.agent_id, now=now, failed=False)
            return WorkerResult(item.work_order_id, item.id, "succeeded")
        except Exception as exc:
            self.lifecycle.release(self.agent_id, now=now, failed=True)
            return WorkerResult(item.work_order_id, item.id, "failed", str(exc))

    def recover(self, *, now: float) -> RecoveryReport:
        recovery = AgentRecovery(self.lifecycle, self.workflow_store)
        return recovery.recover(now=now, queue_timeout=self.queue_timeout)
