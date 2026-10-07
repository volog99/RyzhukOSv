"""Il Control Center: stato, modelli, costi, errori, audit e ripresa dopo crash.

La sezione 15 elenca cio che il Control Center mostra: indice di salute, problemi,
modelli e costi, proposte, cronologia, budget e autonomia. Tutto e ricostruito
dal negozio autorevole (SQLite), mai dalla memoria del processo: cosi la ripresa
dopo un riavvio e una lettura, non una ricostruzione fragile.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from ryzhuk_os.contracts.artifacts import Artifact
from ryzhuk_os.contracts.work_order import WorkOrder, WorkOrderStatus

TERMINAL_STATUSES = (
    WorkOrderStatus.CLOSED,
    WorkOrderStatus.VERIFIED,
    WorkOrderStatus.CANCELLED,
    WorkOrderStatus.REJECTED,
    WorkOrderStatus.FAILED,
    WorkOrderStatus.ROLLED_BACK,
    WorkOrderStatus.QUARANTINED,
)

FAILURE_STATUSES = (
    WorkOrderStatus.FAILED,
    WorkOrderStatus.ROLLED_BACK,
    WorkOrderStatus.QUARANTINED,
)

BLOCKED_STATUSES = (
    WorkOrderStatus.WAITING_DEPENDENCY,
    WorkOrderStatus.WAITING_INPUT,
)


@dataclass(frozen=True)
class HealthReport:
    index: int
    missions: int
    open_work_orders: int
    blocked: int
    failures: int
    reviews_pending: int
    models_used: tuple[str, ...]
    providers: tuple[str, ...]
    total_cost_usd: Decimal

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "missions": self.missions,
            "openWorkOrders": self.open_work_orders,
            "blocked": self.blocked,
            "failures": self.failures,
            "reviewsPending": self.reviews_pending,
            "modelsUsed": list(self.models_used),
            "providers": list(self.providers),
            "totalCostUsd": str(self.total_cost_usd),
        }


class ControlCenter:
    """Legge lo stato autorevole dal repository dei contratti."""

    def __init__(self, repository: Any) -> None:
        self.repository = repository

    @classmethod
    def from_store(cls, store: Any) -> "ControlCenter":
        return cls(store.contracts)

    def work_orders(self, project_id: str = "") -> tuple[WorkOrder, ...]:
        return tuple(self.repository.list("work-order", project_id=project_id))

    def artifacts(self, project_id: str = "") -> tuple[Artifact, ...]:
        return tuple(self.repository.list("artifact", project_id=project_id))

    def events(self) -> tuple[Any, ...]:
        return tuple(self.repository.events())

    def failures(self, project_id: str = "") -> tuple[WorkOrder, ...]:
        return tuple(
            order
            for order in self.work_orders(project_id)
            if order.status in FAILURE_STATUSES
        )

    def blocked(self, project_id: str = "") -> tuple[WorkOrder, ...]:
        return tuple(
            order
            for order in self.work_orders(project_id)
            if order.status in BLOCKED_STATUSES
        )

    def models_used(self, project_id: str = "") -> tuple[str, ...]:
        seen: list[str] = []
        for artifact in self.artifacts(project_id):
            if artifact.model_id and artifact.model_id not in seen:
                seen.append(artifact.model_id)
        return tuple(seen)

    def providers_used(self, project_id: str = "") -> tuple[str, ...]:
        seen: list[str] = []
        for artifact in self.artifacts(project_id):
            if artifact.model_provider and artifact.model_provider not in seen:
                seen.append(artifact.model_provider)
        return tuple(seen)

    def costs(self, project_id: str = "") -> Decimal:
        total = Decimal("0")
        for artifact in self.artifacts(project_id):
            raw = artifact.environment.get("costUsd", "0")
            try:
                total += Decimal(str(raw))
            except (InvalidOperation, ValueError):
                continue
        return total

    def audit_trail(self) -> tuple[dict, ...]:
        return tuple(
            {
                "type": event.event_type,
                "correlationId": event.correlation_id,
                "time": event.time,
            }
            for event in self.events()
        )

    def health(self, project_id: str = "") -> HealthReport:
        orders = self.work_orders(project_id)
        failures = self.failures(project_id)
        blocked = self.blocked(project_id)
        reviews_pending = sum(
            1 for order in orders if order.status is WorkOrderStatus.INDEPENDENT_REVIEW
        )
        open_count = sum(1 for order in orders if order.status not in TERMINAL_STATUSES)
        missions = len({order.correlation_id or order.id for order in orders})
        index = 100
        if orders:
            index -= round(40 * len(failures) / len(orders))
            index -= round(20 * len(blocked) / len(orders))
            index -= round(10 * reviews_pending / len(orders))
        return HealthReport(
            index=max(0, index),
            missions=missions,
            open_work_orders=open_count,
            blocked=len(blocked),
            failures=len(failures),
            reviews_pending=reviews_pending,
            models_used=self.models_used(project_id),
            providers=self.providers_used(project_id),
            total_cost_usd=self.costs(project_id),
        )

    def artifact_breakdown(self, project_id: str = "") -> tuple[dict, ...]:
        """Modelli, provider, snapshot, costi, prove e fonti per ogni artefatto (criterio 25)."""
        rows = []
        for artifact in self.artifacts(project_id):
            rows.append(
                {
                    "id": artifact.id,
                    "kind": artifact.kind,
                    "modelId": artifact.model_id,
                    "modelProvider": artifact.model_provider,
                    "modelSnapshot": artifact.model_snapshot,
                    "costUsd": str(artifact.environment.get("costUsd", "0")),
                    "approvalState": artifact.approval_state.value,
                    "evidence": list(artifact.tests),
                    "provenance": list(artifact.provenance),
                }
            )
        return tuple(rows)

    def snapshot(self, project_id: str = "") -> dict:
        report = self.health(project_id)
        return {
            "health": report.to_dict(),
            "modelsUsed": report.models_used,
            "providers": report.providers,
            "totalCostUsd": str(report.total_cost_usd),
            "failures": [order.id for order in self.failures(project_id)],
            "blocked": [order.id for order in self.blocked(project_id)],
            "artifacts": self.artifact_breakdown(project_id),
            "audit": self.audit_trail(),
        }
