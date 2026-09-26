from __future__ import annotations

from dataclasses import replace

from ryzhuk_os.contracts.work_order import (
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
    WorkOrderStatus,
)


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
    repository, work_order_id: str, result: dict, error: str = ""
) -> int:
    current = repository.get("work-order", work_order_id)
    if current is None:
        raise LookupError(work_order_id)
    if error:
        status = WorkOrderStatus.FAILED
        note = error
    elif result.get("waiting"):
        status = WorkOrderStatus.WAITING_INPUT
        note = result.get("why") or "waiting for input"
    else:
        status = WorkOrderStatus.CLOSED
        note = result.get("why") or "mission finished"
    changed = replace(current, status=status, reviews=current.reviews + (note,))
    return repository.save(changed, expected_revision=current.revision)
