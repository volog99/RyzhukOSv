from __future__ import annotations

import uuid
from dataclasses import replace

from ryzhuk_os.contracts.work_order import (
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
    WorkOrderStatus,
    uscita_waiting_input_ammessa,
)
from ryzhuk_os.contracts.workflow import WorkflowTransition
from ryzhuk_os.durable import WorkflowEngine, can_transition


def work_order_for_mission(
    mission_id: str, boss: dict, objective: str, limits, project_id: str = "local"
) -> WorkOrder:
    return WorkOrder(
        id=mission_id,
        project_id=project_id,
        requesting_office=Office.DIRECTION,
        owning_office=Office.DIRECTION,
        responsible_role=str(boss.get("role") or "Project Governor"),
        objective=objective,
        inputs={
            "missionId": mission_id,
            "bossId": str(boss.get("id") or ""),
            "bossName": str(boss.get("name") or ""),
            "limits": limits.as_dict(),
        },
        acceptance_criteria=("mission reaches a terminal or waiting state",),
        required_evidence=("mission thread",),
        risk_level=RiskLevel.LOW,
        data_classification=DataClassification.INTERNAL,
        correlation_id=mission_id,
    )


def update_from_mission_result(
    repository, work_order_id: str, result: dict, error: str = "", workflow_store=None
) -> int:
    """Porta l'esito della missione sul WorkOrder passando dal motore (`apply`).

    Quando la tabella delle transizioni non ha l'arco (una missione nasce in
    `draft` e da li' non si chiude ne' fallisce), lo stato si salva come prima,
    senza `return_to` per gli stati diversi da `waiting_input`.
    """
    current = repository.get("work-order", work_order_id)
    if current is None:
        raise LookupError(work_order_id)
    result = result or {}
    if error:
        status = WorkOrderStatus.FAILED
        note = error
    elif result.get("waiting"):
        status = WorkOrderStatus.WAITING_INPUT
        note = result.get("why") or "waiting for input"
    else:
        status = WorkOrderStatus.CLOSED
        note = result.get("why") or "mission finished"
    previous = current.status.value
    allowed = can_transition(previous, status.value) and (
        previous != WorkOrderStatus.WAITING_INPUT.value
        or uscita_waiting_input_ammessa(current.return_to, status.value)
    )
    if allowed:
        engine = WorkflowEngine(workflow_store or repository.workflow_store(), repository)
        step = WorkflowTransition(
            id=uuid.uuid4().hex,
            work_order_id=current.id,
            actor="missione",
            target_status=status.value,
            reason=str(note),
            correlation_id=current.correlation_id,
        )
        return engine.apply(current, step, aggiungi_reviews=(note,)).revision
    if status is WorkOrderStatus.WAITING_INPUT:
        return_to = current.return_to if previous == status.value else previous
    else:
        return_to = ""
    changed = replace(
        current, status=status, return_to=return_to, reviews=current.reviews + (note,)
    )
    return repository.save(changed, expected_revision=current.revision)
