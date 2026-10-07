from __future__ import annotations

import uuid
from dataclasses import dataclass

from ryzhuk_os.contracts.common import require_text
from ryzhuk_os.contracts.work_order import (
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
)

DEFAULT_ACCEPTANCE = (
    "the work order reaches a terminal or waiting state",
    "every required evidence is produced and linked",
)
DEFAULT_EVIDENCE = ("work order thread",)


@dataclass(frozen=True)
class Intake:
    request_id: str
    requirements: dict
    brief: str
    work_order: WorkOrder


def _risk(value: str) -> RiskLevel:
    try:
        return RiskLevel(str(value or "").lower())
    except ValueError:
        return RiskLevel.LOW


def _classification(value: str) -> DataClassification:
    try:
        return DataClassification(str(value or "").lower())
    except ValueError:
        return DataClassification.INTERNAL


def _brief(requirements: dict) -> str:
    lines = ["Obiettivo: " + requirements["objective"]]
    if requirements["constraints"]:
        lines.append("Vincoli: " + ", ".join(requirements["constraints"]))
    if requirements["acceptanceCriteria"]:
        lines.append(
            "Criteri di accettazione: " + ", ".join(requirements["acceptanceCriteria"])
        )
    lines.append("Rischio: " + requirements["riskLevel"])
    lines.append("Classificazione dati: " + requirements["dataClassification"])
    return chr(10).join(lines)


def intake_from_request(request: dict, project_id: str = "local") -> Intake:
    objective = require_text("objective", str(request.get("objective") or ""))
    boss = request.get("boss") or {}
    request_id = str(request.get("id") or uuid.uuid4().hex[:12])
    constraints = tuple(request.get("constraints") or ())
    assumptions = tuple(request.get("assumptions") or ())
    acceptance = tuple(request.get("acceptanceCriteria") or DEFAULT_ACCEPTANCE)
    evidence = tuple(request.get("requiredEvidence") or DEFAULT_EVIDENCE)
    risk = _risk(request.get("riskLevel") or "")
    classification = _classification(request.get("dataClassification") or "")

    requirements = {
        "objective": objective,
        "constraints": list(constraints),
        "assumptions": list(assumptions),
        "acceptanceCriteria": list(acceptance),
        "requiredEvidence": list(evidence),
        "riskLevel": risk.value,
        "dataClassification": classification.value,
    }

    work_order = WorkOrder(
        id=request_id,
        project_id=project_id,
        requesting_office=Office.DIRECTION,
        owning_office=Office.DIRECTION,
        responsible_role=str(boss.get("role") or "Project Governor"),
        objective=objective,
        inputs={
            "bossId": str(boss.get("id") or ""),
            "bossName": str(boss.get("name") or ""),
        },
        constraints=constraints,
        assumptions=assumptions,
        acceptance_criteria=acceptance,
        required_evidence=evidence,
        risk_level=risk,
        data_classification=classification,
        correlation_id=request_id,
    )

    return Intake(
        request_id=request_id,
        requirements=requirements,
        brief=_brief(requirements),
        work_order=work_order,
    )
