"""Crash-safe orchestration adapter for governed Work Orders."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Callable
import uuid

from .contracts.workflow import WorkflowCheckpoint
from .durable import WorkflowStore, TransientError, retry, RetryPolicy
from .work_order_execution_bridge import WorkOrderExecutionBridge

@dataclass(frozen=True)
class RecoveryCheckpoint:
    work_order_id: str
    status: str
    position: int
    payload: dict[str, Any]

class DurableExecutionCoordinator:
    """Persists execution boundaries and resumes from the latest checkpoint.

    The concrete side effect remains an injected adapter. Checkpoints are
    authoritative in WorkflowStore and are written before/after execution so
    process crashes can be recovered without inventing new work.
    """

    def __init__(
        self,
        workflow_store: WorkflowStore,
        bridge: WorkOrderExecutionBridge,
        *,
        retry_policy: RetryPolicy | None = None,
        audit: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.workflow_store = workflow_store
        self.bridge = bridge
        self.retry_policy = retry_policy or RetryPolicy()
        self.audit = audit

    def checkpoint(self, work_order_id: str, status: str, payload: dict[str, Any], revision: int = 0) -> RecoveryCheckpoint:
        position = self.workflow_store.next_position(work_order_id)
        cp = WorkflowCheckpoint(
            id="cp_" + uuid.uuid4().hex,
            work_order_id=work_order_id,
            status=status,
            position=position,
            payload=dict(payload),
            revision=revision,
        )
        self.workflow_store.checkpoint(cp)
        self._audit("checkpoint", work_order_id, {"position": position, "status": status})
        return RecoveryCheckpoint(work_order_id, status, position, dict(payload))

    def latest(self, work_order_id: str) -> RecoveryCheckpoint | None:
        cp = self.workflow_store.latest_checkpoint(work_order_id)
        if cp is None:
            return None
        return RecoveryCheckpoint(cp.work_order_id, cp.status, cp.position, dict(cp.payload))

    def execute(
        self,
        work_order_id: str,
        adapter: Any,
        *,
        transient: bool = False,
    ):
        latest = self.latest(work_order_id)
        if latest is None:
            self.checkpoint(work_order_id, "execution_started", {"workOrderId": work_order_id})
        elif latest.status == "execution_succeeded":
            return latest.payload.get("cycle")
        self.checkpoint(work_order_id, "execution_running", {"resumedFrom": latest.position if latest else 0})

        def run():
            try:
                cycle = self.bridge.execute(work_order_id, adapter)
            except TransientError:
                raise
            except Exception:
                raise
            return cycle

        cycle = retry(run, self.retry_policy) if transient else run()
        payload = {
            "cycle": {
                "cycleId": cycle.cycle_id,
                "executionId": cycle.execution_id,
                "status": cycle.status,
                "score": cycle.score,
            },
        }
        self.checkpoint(work_order_id, "execution_succeeded" if cycle.status == "succeeded" else "execution_finished", payload)
        return cycle

    def recover(self, work_order_id: str) -> RecoveryCheckpoint | None:
        latest = self.latest(work_order_id)
        if latest is None:
            return None
        self._audit("recover", work_order_id, {"status": latest.status, "position": latest.position})
        return latest

    def _audit(self, event: str, work_order_id: str, payload: dict[str, Any]) -> None:
        if self.audit:
            self.audit({"event": "durable." + event, "workOrderId": work_order_id, **payload})
