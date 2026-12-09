"""La collaborazione fra uffici: task cross-office, dipendenze, handoff e revisioni.

Il workflow engine della sezione 8 non lascia che modelli o tool impostino da soli
uno stato finale: qui vivono i controlli che bloccano le consegne incomplete, le
dipendenze non soddisfatte, i rilasci senza revisione indipendente e i passaggi di
consegna (che cambiano ruolo o agente, regola di S03), tutti legati dallo stesso
correlation ID.
"""

from __future__ import annotations

from collections.abc import Container, Iterable, Sequence
from dataclasses import replace

from ryzhuk_os.contracts.common import ContractValidationError, utc_now
from ryzhuk_os.contracts.handoff import (
    SAME_HANDS,
    Handoff,
    HandoffStatus,
    changes_role_or_agent,
)
from ryzhuk_os.contracts.work_order import Office, WorkOrder, WorkOrderStatus
from ryzhuk_os.offices import profile_for

SATISFIED_STATUSES = (WorkOrderStatus.VERIFIED, WorkOrderStatus.CLOSED)
RELEASE_READY_STATUSES = (WorkOrderStatus.INTEGRATION_REVIEW,)


def unsatisfied_dependencies(order: WorkOrder, satisfied: Container[str]) -> tuple[str, ...]:
    """Le dipendenze dell ordine che non risultano ancora soddisfatte."""
    return tuple(item for item in order.dependencies if item not in satisfied)


def dependencies_ready(order: WorkOrder, satisfied: Container[str]) -> bool:
    return not unsatisfied_dependencies(order, satisfied)


def ready_orders(orders: Iterable[WorkOrder], satisfied: Container[str]) -> tuple[WorkOrder, ...]:
    return tuple(order for order in orders if dependencies_ready(order, satisfied))


def blocked_orders(orders: Iterable[WorkOrder], satisfied: Container[str]) -> tuple[WorkOrder, ...]:
    return tuple(order for order in orders if not dependencies_ready(order, satisfied))


def with_dependency_status(order: WorkOrder, satisfied: Container[str]) -> WorkOrder:
    """Le dipendenze non soddisfatte portano l ordine in waiting_dependency.

    Quando la dipendenza si chiude l ordine torna in planned, che e lo stato
    precedente nella sequenza normativa della sezione 8.
    """
    missing = unsatisfied_dependencies(order, satisfied)
    if missing and order.status is not WorkOrderStatus.WAITING_DEPENDENCY:
        return replace(
            order,
            status=WorkOrderStatus.WAITING_DEPENDENCY,
            revision=order.revision + 1,
            updated_at=utc_now(),
        )
    if not missing and order.status is WorkOrderStatus.WAITING_DEPENDENCY:
        return replace(
            order,
            status=WorkOrderStatus.PLANNED,
            revision=order.revision + 1,
            updated_at=utc_now(),
        )
    return order


def cross_office_order(
    order: WorkOrder,
    *,
    new_id: str,
    owning_office: Office,
    responsible_role: str,
    objective: str,
) -> WorkOrder:
    """Un task cross-office: altro ufficio, stessa catena e dipendenza sull origine."""
    if owning_office == order.owning_office:
        raise ContractValidationError("a cross-office task needs a different office")
    if new_id == order.id:
        raise ContractValidationError("a cross-office task needs a new identifier")
    profile = profile_for(owning_office)
    if responsible_role not in profile.roles:
        raise ContractValidationError(
            "unknown role for office " + owning_office.value + ": " + responsible_role
        )
    now = utc_now()
    return replace(
        order,
        id=new_id,
        requesting_office=order.owning_office,
        owning_office=owning_office,
        responsible_role=responsible_role,
        objective=objective,
        status=WorkOrderStatus.DRAFT,
        dependencies=(order.id,),
        attempt=0,
        artifacts=(),
        reviews=(),
        approvals=(),
        revision=0,
        created_at=now,
        updated_at=now,
    )


def propose_handoff(
    order: WorkOrder,
    *,
    handoff_id: str,
    to_office: Office,
    to_role: str,
    deliverable: str,
    acceptance: str,
    evidence: Sequence[str],
    from_agent: str = "",
    to_agent: str = "",
) -> Handoff:
    """Un ruolo (o agente) non consegna a se stesso, e non consegna senza evidenze.

    Regola di S03: conta il cambio di ruolo o di agente, non di ufficio.
    """
    if to_office == order.owning_office and not changes_role_or_agent(
        order.responsible_role, to_role, from_agent, to_agent
    ):
        raise ContractValidationError(SAME_HANDS)
    target = profile_for(to_office)
    if to_role not in target.roles:
        raise ContractValidationError("unknown role for office " + to_office.value + ": " + to_role)
    return Handoff(
        id=handoff_id,
        project_id=order.project_id,
        work_order_id=order.id,
        correlation_id=order.correlation_id or order.id,
        from_office=order.owning_office,
        to_office=to_office,
        from_role=order.responsible_role,
        to_role=to_role,
        deliverable=deliverable,
        acceptance=acceptance,
        evidence=tuple(evidence),
        from_agent=from_agent,
        to_agent=to_agent,
    )


def accept_handoff(
    handoff: Handoff,
    *,
    to_role: str,
    received_evidence: Sequence[str],
    to_agent: str = "",
) -> Handoff:
    """Solo il ruolo (e l'agente, se nominato) atteso accetta, con tutte le evidenze.

    Chi ha proposto il passaggio non puo' accettarlo (S03).
    """
    if handoff.status is not HandoffStatus.PROPOSED:
        raise ContractValidationError("only a proposed handoff can be accepted")
    if to_role != handoff.to_role:
        raise ContractValidationError("the receiver must be the expected role: " + handoff.to_role)
    receiver = (to_agent or "").strip()
    if receiver and receiver == handoff.from_agent.strip():
        raise ContractValidationError(
            "un agente non puo' accettare il proprio passaggio di consegne: " + receiver
        )
    expected = handoff.to_agent.strip()
    if expected and receiver != expected:
        raise ContractValidationError("il passaggio lo accetta solo l'agente atteso: " + expected)
    received = set(received_evidence)
    missing = tuple(item for item in handoff.evidence if item not in received)
    if missing:
        raise ContractValidationError("the handoff is incomplete: missing " + ", ".join(missing))
    return replace(
        handoff,
        status=HandoffStatus.ACCEPTED,
        received_evidence=tuple(received_evidence),
        revision=handoff.revision + 1,
        updated_at=utc_now(),
    )


def complete_handoff(handoff: Handoff) -> Handoff:
    """Si completa solo cio che e stato accettato."""
    if handoff.status is not HandoffStatus.ACCEPTED:
        raise ContractValidationError("only an accepted handoff can be completed")
    return replace(
        handoff,
        status=HandoffStatus.COMPLETED,
        revision=handoff.revision + 1,
        updated_at=utc_now(),
    )


def reject_handoff(handoff: Handoff, reason: str) -> Handoff:
    """Si respinge con una motivazione: nessun silenzio sulle consegne incomplete."""
    if handoff.status not in (HandoffStatus.PROPOSED, HandoffStatus.ACCEPTED):
        raise ContractValidationError("only a proposed or accepted handoff can be rejected")
    if not (reason or "").strip():
        raise ContractValidationError("a rejected handoff needs a reason")
    return replace(
        handoff,
        status=HandoffStatus.REJECTED,
        note=reason.strip(),
        revision=handoff.revision + 1,
        updated_at=utc_now(),
    )


def release_blockers(order: WorkOrder, evidence: Sequence[str] = ()) -> tuple[str, ...]:
    """Nessun rilascio senza revisione indipendente o con evidenze mancanti."""
    blockers: list[str] = []
    if order.status not in RELEASE_READY_STATUSES:
        blockers.append("the order is not in integration review")
    if not order.reviews:
        blockers.append("independent review is missing")
    received = set(evidence)
    missing = tuple(item for item in order.required_evidence if item not in received)
    if missing:
        blockers.append("missing evidence: " + ", ".join(missing))
    return tuple(blockers)


def can_release(order: WorkOrder, evidence: Sequence[str] = ()) -> bool:
    return not release_blockers(order, evidence)


def correlation_chain(orders: Iterable[WorkOrder]) -> dict[str, tuple[WorkOrder, ...]]:
    """Le catene di lavoro, raggruppate per correlation ID stabile."""
    chains: dict[str, list[WorkOrder]] = {}
    for order in orders:
        key = order.correlation_id or order.id
        chains.setdefault(key, []).append(order)
    return {key: tuple(items) for key, items in chains.items()}
