"""Recovery coordinator: ripristino dopo crash senza introdurre storage parallelo."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .agent_lifecycle import AgentLifecycle


@dataclass(frozen=True)
class RecoveryReport:
    offline_agents: tuple[str, ...] = ()
    stale_queue_items: tuple[str, ...] = ()
    restored_work_orders: tuple[str, ...] = ()

    def to_dict(self):
        return {
            "offlineAgents": list(self.offline_agents),
            "staleQueueItems": list(self.stale_queue_items),
            "restoredWorkOrders": list(self.restored_work_orders),
        }


class AgentRecovery:
    """Coordina lifecycle e WorkflowStore esistenti; nessuna persistenza nuova."""

    def __init__(self, lifecycle: AgentLifecycle, workflow_store: Any):
        self.lifecycle = lifecycle
        self.workflow_store = workflow_store

    def recover(self, *, now: float, queue_timeout: float = 60.0) -> RecoveryReport:
        offline = self.lifecycle.sweep(now=now)
        stale = self.workflow_store.stale_items(queue_timeout)
        restored = []
        for item in stale:
            reset_observed = getattr(self.workflow_store, "requeue_stale", None)
            if reset_observed is not None:
                if reset_observed(item) is None:
                    continue
            else:
                reset = getattr(self.workflow_store, "requeue", None)
                if reset is not None:
                    reset(item.id)
            if self.workflow_store.latest_checkpoint(item.work_order_id) is not None:
                restored.append(item.work_order_id)
        return RecoveryReport(
            tuple(offline), tuple(i.id for i in stale), tuple(dict.fromkeys(restored))
        )
