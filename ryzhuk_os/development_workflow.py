from __future__ import annotations

from dataclasses import replace
from typing import Any

from .contracts.common import ContractValidationError, require_text
from .contracts.development import DevelopmentResult, EvidenceRef, StructuredFailure
from .contracts.work_order import WorkOrder, WorkOrderStatus


class DevelopmentWorkflow:
    """Small, deterministic WorkOrder state machine for the developer peers.

    Persistence is deliberately injected later through the existing contract
    repository. The state machine itself has no filesystem or process access.
    """

    _ALLOWED = {
        "accepted": {"start", "cancel"},
        "queued": {"start"},
        "running": {"verify", "fail", "cancel"},
        "verifying": {"request_approval", "fail", "cancel"},
        "awaiting_approval": {"approve", "reject", "fail", "cancel"},
    }

    def __init__(self) -> None:
        self._orders: dict[str, WorkOrder] = {}
        self._results: dict[str, DevelopmentResult] = {}
        self._evidence: dict[str, list[EvidenceRef]] = {}
        self._approval_counter = 0

    def submit(self, order: WorkOrder) -> DevelopmentResult:
        if order.id in self._orders:
            raise ContractValidationError("work order has already been submitted")
        if order.status is not WorkOrderStatus.DRAFT:
            raise ContractValidationError("only draft work orders can be submitted")
        self._orders[order.id] = replace(order, status=WorkOrderStatus.QUEUED)
        result = self._result(order.id, "accepted")
        self._results[order.id] = result
        return result

    def get(self, work_order_id: str) -> DevelopmentResult:
        require_text("work_order_id", work_order_id)
        try:
            return self._results[work_order_id]
        except KeyError as error:
            raise ContractValidationError("unknown work order: " + work_order_id) from error

    def transition(self, work_order_id: str, event: str, **data: Any) -> DevelopmentResult:
        current = self.get(work_order_id)
        allowed = self._ALLOWED.get(current.status, set())
        if event not in allowed:
            raise ContractValidationError(
                f"invalid transition {current.status} -> {event} for {work_order_id}"
            )
        if event == "start":
            return self._save(work_order_id, "running", WorkOrderStatus.RUNNING)
        if event == "verify":
            return self._save(work_order_id, "verifying", WorkOrderStatus.VERIFYING)
        if event == "request_approval":
            self.request_owner_approval(
                work_order_id,
                str(data.get("action") or "commit.prepare"),
            )
            return self.get(work_order_id)
        if event == "approve":
            if not current.evidence:
                raise ContractValidationError("success requires evidence")
            return self._save(work_order_id, "succeeded", WorkOrderStatus.RELEASED)
        if event == "reject":
            rejection = StructuredFailure(
                "OWNER_REJECTED",
                "approval",
                "owner rejected",
                False,
                True,
            )
            return self.fail(work_order_id, rejection)
        if event == "cancel":
            return self.cancel(
                work_order_id,
                str(data.get("reason") or "cancelled"),
            )
        if event == "fail":
            failure_value = data.get("failure")
            if not isinstance(failure_value, StructuredFailure):
                raise ContractValidationError("failure transition requires StructuredFailure")
            return self.fail(work_order_id, failure_value)
        raise ContractValidationError("unsupported transition event: " + event)

    def add_evidence(self, work_order_id: str, evidence: EvidenceRef) -> DevelopmentResult:
        current = self.get(work_order_id)
        if evidence.work_order_id != work_order_id:
            raise ContractValidationError("evidence belongs to another work order")
        items = self._evidence.setdefault(work_order_id, [])
        if evidence.evidence_id in {item.evidence_id for item in items}:
            raise ContractValidationError("duplicate evidence")
        items.append(evidence)
        updated = replace(current, evidence=tuple(items))
        self._results[work_order_id] = updated
        return updated

    def request_owner_approval(self, work_order_id: str, action: str) -> str:
        current = self.get(work_order_id)
        if current.status != "verifying":
            raise ContractValidationError("approval request requires verifying state")
        require_text("action", action)
        self._approval_counter += 1
        approval_id = f"approval-{work_order_id}-{self._approval_counter}"
        self._save(
            work_order_id, "awaiting_approval", WorkOrderStatus.AWAITING_APPROVAL, approval_id
        )
        return approval_id

    def fail(self, work_order_id: str, failure: StructuredFailure) -> DevelopmentResult:
        current = self.get(work_order_id)
        if current.status not in {"running", "verifying", "awaiting_approval"}:
            raise ContractValidationError("failure transition is not allowed")
        updated = replace(
            current,
            status="failed",
            failure=failure,
            finished_at=current.finished_at or current.created_at,
        )
        self._results[work_order_id] = updated
        self._orders[work_order_id] = replace(
            self._orders[work_order_id], status=WorkOrderStatus.FAILED
        )
        return updated

    def cancel(self, work_order_id: str, reason: str) -> DevelopmentResult:
        current = self.get(work_order_id)
        require_text("reason", reason)
        if current.status in {"succeeded", "failed", "cancelled"}:
            raise ContractValidationError("terminal work order cannot be cancelled")
        failure = StructuredFailure("CANCELLED", "workflow", reason, False, False)
        updated = replace(
            current,
            status="cancelled",
            failure=failure,
            finished_at=current.finished_at or current.created_at,
        )
        self._results[work_order_id] = updated
        self._orders[work_order_id] = replace(
            self._orders[work_order_id], status=WorkOrderStatus.CANCELLED
        )
        return updated

    def _result(self, work_order_id: str, status: str) -> DevelopmentResult:
        return DevelopmentResult(
            work_order_id=work_order_id,
            run_id=f"run-{work_order_id}",
            status=status,
            workspace_id=f"workspace-{work_order_id}",
            branch=f"ryzhuk/{work_order_id}",
        )

    def _save(
        self,
        work_order_id: str,
        status: str,
        work_order_status: WorkOrderStatus,
        approval_request_id: str | None = None,
    ) -> DevelopmentResult:
        current = self.get(work_order_id)
        updated = replace(
            current,
            status=status,
            approval_request_id=approval_request_id or current.approval_request_id,
        )
        self._results[work_order_id] = updated
        self._orders[work_order_id] = replace(self._orders[work_order_id], status=work_order_status)
        return updated
