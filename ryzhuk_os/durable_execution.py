"""Crash-safe orchestration adapter for governed Work Orders."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from typing import Any, Callable

from .agent_execution import AgentCycle, AgentProposal
from .contracts.workflow import WorkflowCheckpoint
from .durable import (
    PermanentError,
    RetryPolicy,
    TransientError,
    WorkflowEngine,
    WorkflowStore,
    retry,
)
from .work_order_execution_bridge import WorkOrderExecutionBridge
from .work_orders import WorkOrderClaimError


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
        self.engine = WorkflowEngine(workflow_store)

    def checkpoint(
        self,
        work_order_id: str,
        status: str,
        payload: dict[str, Any],
        revision: int = 0,
    ) -> RecoveryCheckpoint:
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
        self._audit(
            "checkpoint", work_order_id, {"position": position, "status": status}
        )
        return RecoveryCheckpoint(work_order_id, status, position, dict(payload))

    def latest(self, work_order_id: str) -> RecoveryCheckpoint | None:
        cp = self.workflow_store.latest_checkpoint(work_order_id)
        if cp is None:
            return None
        return RecoveryCheckpoint(
            cp.work_order_id, cp.status, cp.position, dict(cp.payload)
        )

    def execute(
        self,
        work_order_id: str,
        adapter: Any,
        *,
        transient: bool = False,
    ):
        repository = self.bridge.work_orders.repository
        try:
            self.workflow_store.require_shared_storage(repository)
        except ValueError as error:
            raise WorkOrderClaimError("execution result storage is not shared") from error
        checkpoint, claimed = self.workflow_store.begin_work_execution(work_order_id)
        if not claimed:
            if checkpoint.status == "execution_running":
                self._audit("replay_blocked", work_order_id, {"position": checkpoint.position})
                raise WorkOrderClaimError(
                    "L'esito del tentativo precedente non è confermato: verifica prima di riprovare."
                )
            payload = checkpoint.payload.get("cycle")
            if not isinstance(payload, dict) or not isinstance(payload.get("proposal"), dict):
                raise WorkOrderClaimError("Risultato salvato non verificabile: non rieseguo l'incarico.")
            proposal = AgentProposal(**payload["proposal"])
            return AgentCycle(
                cycle_id=str(payload.get("cycleId") or ""),
                proposal=proposal,
                stages=list(payload.get("stages") or []),
                execution_id=str(payload.get("executionId") or ""),
                result=dict(payload.get("result") or {}),
                score=payload.get("score"),
                status=str(payload.get("status") or "succeeded"),
                error=str(payload.get("error") or ""),
            )
        self._audit(
            "checkpoint", work_order_id, {"position": checkpoint.position, "status": checkpoint.status}
        )

        def run():
            return self.bridge.execute(work_order_id, adapter, finalize=False)

        try:
            cycle = retry(run, self.retry_policy) if transient else run()
        except TransientError as exc:
            self.workflow_store.dead_letter_work_order(
                work_order_id, str(exc), {"stage": "execution", "retryExhausted": True}
            )
            self.checkpoint(work_order_id, "dead_letter", {"reason": str(exc)})
            self._audit("dead_letter", work_order_id, {"reason": str(exc)})
            raise
        except PermanentError as exc:
            self.checkpoint(
                work_order_id,
                "execution_failed",
                {"error": str(exc), "permanent": True},
            )
            self._audit("failed", work_order_id, {"reason": str(exc)})
            raise
        payload = {
            "cycle": {
                "cycleId": cycle.cycle_id,
                "executionId": cycle.execution_id,
                "status": cycle.status,
                "score": cycle.score,
                "stages": list(cycle.stages),
                "result": dict(cycle.result),
                "error": cycle.error,
                "proposal": asdict(cycle.proposal),
            },
        }
        try:
            finished = self.workflow_store.record_work_execution_result(
                checkpoint,
                "execution_succeeded" if cycle.status == "succeeded" else "execution_finished",
                payload,
                repository=repository,
                finalize=lambda: self.bridge.finalize(cycle),
            )
        except Exception as error:
            # At this boundary the adapter already ran. A storage error is
            # never permission to mark it failed and call it a second time.
            raise WorkOrderClaimError(
                "Esito non registrato: verifica il risultato prima di riprovare."
            ) from error
        self._audit(
            "checkpoint", work_order_id, {"position": finished.position, "status": finished.status}
        )
        return cycle

    def recover(self, work_order_id: str) -> RecoveryCheckpoint | None:
        latest = self.latest(work_order_id)
        if latest is None:
            return None
        self._audit(
            "recover",
            work_order_id,
            {"status": latest.status, "position": latest.position},
        )
        return latest

    def _audit(self, event: str, work_order_id: str, payload: dict[str, Any]) -> None:
        if self.audit:
            self.audit(
                {"event": "durable." + event, "workOrderId": work_order_id, **payload}
            )

    def register_compensation(
        self,
        work_order_id: str,
        operation_id: str,
        undo_action: str,
        undo: Callable[[], None],
    ) -> None:
        from .contracts.workflow import CompensationRecord

        record = CompensationRecord(
            id="comp_" + uuid.uuid4().hex,
            work_order_id=work_order_id,
            operation_id=operation_id,
            undo_action=undo_action,
        )
        self.workflow_store.save_compensation(record)
        self.engine.register_compensation(operation_id, undo)
        self._audit(
            "compensation_registered", work_order_id, {"operationId": operation_id}
        )

    def compensate(self, order: Any):
        self.checkpoint(order.id, "compensating", {"workOrderId": order.id})
        result = self.engine.compensate(order)
        self.checkpoint(order.id, "rolled_back", {"workOrderId": order.id})
        self._audit("compensated", order.id, {"status": result.status.value})
        return result
