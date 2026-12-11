from __future__ import annotations

import uuid

from ryzhuk_os.contracts.work_order import (
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
    WorkOrderStatus,
    uscita_waiting_input_ammessa,
)
from ryzhuk_os.contracts.workflow import WorkflowTransition
from ryzhuk_os.durable import (
    ESITI_MISSIONE,
    MARCA_PROVENIENZA_MISSIONE,
    PolicyError,
    WorkflowEngine,
    can_transition,
    ordine_di_missione,
)
from ryzhuk_os.guardrails import redact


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
    """Porta l'esito della missione sul WorkOrder passando sempre dal motore.

    - Arco ammesso dalla tabella (e dalla guardia di `waiting_input`): `apply`.
    - Chiusura o errore da `draft`: `esito_missione`, transizione marcata che
      `replay` riconosce e `apply` rifiuta (in tabella non c'e' draft->closed).
    - Chiusura o errore da `waiting_input` che torna a `draft`: prima il ritorno
      guardato con `apply`, poi l'esito marcato. Se ci si ferma in mezzo l'ordine
      resta in `draft`, uno stato coerente. Una missione messa in attesa prima
      di MZ0b (senza `return_to`) torna a draft con `MARCA_PROVENIENZA_MISSIONE`.
    - Il motivo passa da `redact` prima di transizioni, revisioni ed eventi.
    - Ogni altro caso: `PolicyError`, mai un salvataggio diretto.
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
    note = redact(str(note)).strip() or "mission finished"
    engine = WorkflowEngine(workflow_store or repository.workflow_store(), repository)

    def step(target: str, reason: str, evidence: tuple[str, ...] = ()) -> WorkflowTransition:
        return WorkflowTransition(
            id=uuid.uuid4().hex,
            work_order_id=current.id,
            actor="missione",
            target_status=target,
            reason=reason,
            evidence=evidence,
            correlation_id=current.correlation_id,
        )

    previous = current.status.value
    target = status.value
    waiting = WorkOrderStatus.WAITING_INPUT.value
    if can_transition(previous, target) and (
        previous != waiting or uscita_waiting_input_ammessa(current.return_to, target)
    ):
        return engine.apply(current, step(target, note), aggiungi_reviews=(note,)).revision
    if target not in ESITI_MISSIONE:
        raise PolicyError("la missione non puo' passare da " + previous + " a " + target)
    if previous == waiting and current.return_to == WorkOrderStatus.DRAFT.value:
        current = engine.apply(current, step(current.return_to, note))
        previous = current.status.value
    elif previous == waiting and not current.return_to and ordine_di_missione(current):
        # Dato scritto prima di MZ0b: la missione nasce in draft, e li' torna.
        marca = (MARCA_PROVENIENZA_MISSIONE,)
        current = engine.apply(current, step(WorkOrderStatus.DRAFT.value, note, marca))
        previous = current.status.value
    if previous != WorkOrderStatus.DRAFT.value:
        raise PolicyError("l'esito della missione vale solo da draft, non da " + previous)
    return engine.esito_missione(current, target, note).revision
