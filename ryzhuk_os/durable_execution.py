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
)
from .work_order_execution_bridge import WorkOrderExecutionBridge
from .work_orders import WorkOrder, WorkOrderClaimError

_RESUME_DECISIONS = {
    "execution_returned": "finish",
    "execution_running": "verify",
    "execution_failed": "verify",
    "dead_letter": "verify",
    "execution_succeeded": "done",
    "execution_finished": "done",
}


def resume_decision(workflow_store: WorkflowStore, work_order_id: str) -> tuple[str, int]:
    """What a restart may do with an order, from its last execution checkpoint (MZ4d).

    ``fresh``: no attempt in this round, it can be queued; ``finish``: the worker
    returned, ``execute`` records the saved result without running it again;
    ``verify``: unconfirmed or failed attempt, never re-run automatically;
    ``done``: the result is recorded. The int is the last checkpoint position.
    """
    if not work_order_id:
        return "fresh", 0
    latest = workflow_store.latest_checkpoint(work_order_id)
    position = latest.position if latest is not None else 0
    execution = workflow_store.work_execution_status(work_order_id)
    if execution is None:
        return "fresh", position
    return _RESUME_DECISIONS.get(str(execution.get("status") or ""), "verify"), position


class GovernedRecovery:
    """The ports of ``motore.ripresa.recover`` bound to the authoritative modules (MZ4d).

    Brake and pauses come from ``Gate``, the permission (``sessioni_controllo``) and its
    signed ledger row from ``permissions.authorize``. ``packets`` (``.resume(mission,
    order)``) and ``requeue_sessions`` (sessions of a stage, AS4a/AS7b) are optional.
    """

    def __init__(
        self,
        store: Any,
        gate: Any,
        actor: Any,
        *,
        packets: Any = None,
        requeue_sessions: Callable[[Any], int] | None = None,
        heartbeat_timeout: float = 120.0,
        priority: int = 0,
    ) -> None:
        self.store = store
        self.gate = gate
        self.actor = actor
        self.packets = packets
        self.requeue_sessions = requeue_sessions
        self.scadenza_battito = float(heartbeat_timeout)
        self.priorita = int(priority)

    def recover(self, *, all_avvio: bool = False):
        """Un giro di ripresa; `all_avvio=True` solo da `requeue_on_boot` (AS7b)."""
        from .motore.ripresa import recover

        return recover(self.store, self, all_avvio=all_avvio)

    def _agent_id(self) -> str:
        from . import permissions

        if getattr(self.actor, "kind", "") == "regia":
            return permissions.ASSISTANT_AGENT_ID
        return permissions.MANAGER_AGENT_ID

    def fermo(self) -> str:
        if self.gate.paused():
            return "il freno e' tirato dal pannello"
        if getattr(self.actor, "kind", "") == "capo":
            return ""
        if self.in_pausa(self._agent_id()):
            return "chi riprende i lavori e' in pausa dalla plancia"
        return ""

    def in_pausa(self, agente: str) -> bool:
        agent_paused = getattr(self.gate, "agent_paused", None)
        return bool(agent_paused is not None and agente and agent_paused(agente))

    def decisione(self, work_order_id: str) -> tuple[str, int]:
        return resume_decision(self.store.workflow_store, work_order_id)

    def autorizza(self, dettaglio: str) -> tuple[str, str]:
        from . import permissions
        from .gate import Denied

        try:
            permissions.authorize(
                self.store, self.gate, self.actor, "sessioni_controllo", dettaglio
            )
        except permissions.ProposalRequired:
            return "proposta", "decide il capo"
        except Denied as error:
            return "negato", str(error)
        return "ok", ""

    def annota(self, esito: str, dettaglio: str, perche: str = "") -> None:
        kind = getattr(self.actor, "kind", "") or "sconosciuto"
        self.store.note_action("ripresa", esito, None, dettaglio, perche, actor=kind)

    def pacchetto(self, tappa: Any) -> dict:
        if self.packets is None:
            return {}
        inputs = tappa.inputs if isinstance(tappa.inputs, dict) else {}
        packet = self.packets.resume(str(inputs.get("missionId") or ""), tappa.id)
        return packet.to_dict() if packet is not None else {}

    def riaccoda_sessioni(self, tappa: Any) -> int:
        if self.requeue_sessions is None:
            return 0
        return int(self.requeue_sessions(tappa) or 0)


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

    A reservation without a confirmed outcome blocks automatic re-execution;
    only ``acknowledge_unconfirmed`` (an explicit, ledgered operator act)
    reopens it. A ``TransientError`` leaves the outcome unconfirmed too (the
    side effect may have happened). ``retry_policy`` and ``transient`` are
    kept only for the worker API and do not trigger automatic retries.
    """

    def __init__(
        self,
        workflow_store: WorkflowStore,
        bridge: WorkOrderExecutionBridge,
        *,
        retry_policy: RetryPolicy | None = None,
        audit: Callable[[dict[str, Any]], None] | None = None,
        ledger: Any = None,
    ) -> None:
        self.workflow_store = workflow_store
        self.bridge = bridge
        self.retry_policy = retry_policy or RetryPolicy()
        self.audit = audit
        # S01: un esito non confermato accettato a mano conta come spesa.
        self.ledger = ledger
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
        expected: WorkOrder | None = None,
    ):
        repository = self.bridge.work_orders.repository
        try:
            self.workflow_store.require_shared_storage(repository)
        except ValueError as error:
            raise WorkOrderClaimError("execution result storage is not shared") from error
        order = expected if expected is not None else self.bridge.work_orders.get(work_order_id)
        if order.id != work_order_id:
            raise WorkOrderClaimError("execution reservation must match the work order")
        try:
            checkpoint, claimed = self.workflow_store.begin_work_execution(
                work_order_id,
                repository=repository,
                claim=lambda: self.bridge.claim(order).revision,
            )
        except WorkOrderClaimError:
            raise
        except Exception as error:
            raise WorkOrderClaimError("execution reservation could not be saved") from error
        if not claimed:
            if checkpoint.status == "execution_running":
                self._audit("replay_blocked", work_order_id, {"position": checkpoint.position})
                raise WorkOrderClaimError(
                    "L'esito del tentativo precedente non è confermato: verifica prima di riprovare."
                )
            cycle = self._decode_cycle(checkpoint)
            if checkpoint.status == "execution_returned":
                self._finish_returned(checkpoint, cycle)
            return cycle
        self._audit(
            "checkpoint",
            work_order_id,
            {"position": checkpoint.position, "status": checkpoint.status},
        )

        try:
            cycle = self.bridge.execute_claimed(work_order_id, checkpoint.revision, adapter)
        except TransientError as exc:
            # Even a transient transport error may happen after a side effect.
            # Do not retry an adapter without a provider-level idempotency guarantee.
            raise WorkOrderClaimError(
                "Esito non confermato dopo un errore temporaneo: nessun riavvio automatico."
            ) from exc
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
            receipt = self.workflow_store.save_work_execution_receipt(checkpoint, payload)
        except Exception as error:
            raise WorkOrderClaimError(
                "Esito non registrato: verifica il risultato prima di riprovare."
            ) from error
        self._finish_returned(receipt, cycle)
        return cycle

    @staticmethod
    def _decode_cycle(checkpoint: WorkflowCheckpoint) -> AgentCycle:
        payload = checkpoint.payload.get("cycle")
        if not isinstance(payload, dict) or not isinstance(payload.get("proposal"), dict):
            raise WorkOrderClaimError(
                "Risultato salvato non verificabile: non rieseguo l'incarico."
            )
        try:
            proposal = AgentProposal(**payload["proposal"])
            if proposal.work_order_id != checkpoint.work_order_id:
                raise ValueError("the saved result belongs to another order")
            if payload["status"] not in {"succeeded", "failed", "blocked"}:
                raise ValueError("execution result has no final state")
            return AgentCycle(
                cycle_id=str(payload["cycleId"]),
                proposal=proposal,
                stages=list(payload.get("stages") or []),
                execution_id=str(payload.get("executionId") or ""),
                result=dict(payload.get("result") or {}),
                score=payload.get("score"),
                status=payload["status"],
                error=str(payload.get("error") or ""),
            )
        except (ValueError, KeyError, TypeError) as error:
            raise WorkOrderClaimError("Risultato salvato non verificabile.") from error

    def finish_saved_execution(
        self,
        work_order_id: str,
        expected_position: int,
        *,
        operator_id: str,
    ) -> WorkflowCheckpoint:
        """Reconcile a recorded result, never start or retry an execution."""
        receipt = self.workflow_store.current_work_execution(work_order_id)
        if (
            receipt is not None
            and receipt.status in {"execution_finished", "execution_succeeded"}
            and receipt.payload.get("receiptPosition") == expected_position
        ):
            return receipt
        if (
            receipt is None
            or receipt.status != "execution_returned"
            or receipt.position != expected_position
        ):
            raise WorkOrderClaimError("Non c’è un risultato da registrare a questa revisione.")
        return self._finish_returned(receipt, self._decode_cycle(receipt), operator_id=operator_id)

    def acknowledge_unconfirmed(
        self,
        work_order_id: str,
        expected_position: int,
        *,
        operator_id: str,
        reason: str,
    ) -> WorkflowCheckpoint:
        """Operator act: the unconfirmed attempt is closed and the order can run again."""
        work_orders = self.bridge.work_orders

        def reopen() -> None:
            order = work_orders.get(work_order_id)
            if order.state in {"assigned", "in_progress", "blocked"}:
                work_orders.fail(work_order_id)
            elif order.state != "failed":
                raise WorkOrderClaimError("L'incarico è chiuso: non si può riaprire.")

        try:
            closed = self.workflow_store.acknowledge_unconfirmed_execution(
                work_order_id,
                expected_position,
                repository=work_orders.repository,
                reopen=reopen,
                operator_id=operator_id,
                reason=reason,
            )
        except WorkOrderClaimError:
            raise
        except Exception as error:
            raise WorkOrderClaimError(
                "Nessun esito non confermato da chiudere a questa posizione."
            ) from error
        self._audit(
            "unconfirmed_acknowledged",
            work_order_id,
            {"position": closed.position, "operatorId": operator_id},
        )
        if hasattr(self.ledger, "write_cost"):
            # Il fornitore puo' aver addebitato anche senza esito: si conta per eccesso.
            from .cost_governor import record_unconfirmed

            record_unconfirmed(self.ledger, work_order_id, operator_id)
        return closed

    def _finish_returned(
        self,
        receipt: WorkflowCheckpoint,
        cycle: AgentCycle,
        *,
        operator_id: str = "",
    ) -> WorkflowCheckpoint:
        try:
            finished = self.workflow_store.record_work_execution_result(
                receipt,
                "execution_succeeded" if cycle.status == "succeeded" else "execution_finished",
                repository=self.bridge.work_orders.repository,
                finalize=lambda: self.bridge.finalize(cycle),
                operator_id=operator_id,
            )
        except Exception as error:
            # The worker already returned. Never start it again to repair a write.
            raise WorkOrderClaimError(
                "Risultato ricevuto ma non registrato sull’incarico."
            ) from error
        self._audit(
            "checkpoint",
            receipt.work_order_id,
            {"position": finished.position, "status": finished.status},
        )
        return finished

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
            self.audit({"event": "durable." + event, "workOrderId": work_order_id, **payload})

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
        self._audit("compensation_registered", work_order_id, {"operationId": operation_id})

    def compensate(self, order: Any):
        self.checkpoint(order.id, "compensating", {"workOrderId": order.id})
        result = self.engine.compensate(order)
        self.checkpoint(order.id, "rolled_back", {"workOrderId": order.id})
        self._audit("compensated", order.id, {"status": result.status.value})
        return result
