"""Stato di salute aggregato con diagnostica azionabile.

Ogni componente (assistente, voce, modelli, memoria, database, Governor, GPU,
disco…) riporta uno stato healthy/degraded/unavailable. L'aggregazione espone lo
stato complessivo senza fermare l'applicazione in modalità degradata.
"""

from __future__ import annotations

from dataclasses import dataclass

STATUSES = ("healthy", "degraded", "unavailable")


@dataclass(frozen=True)
class HealthCheck:
    component: str
    status: str
    detail: str = ""

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError("unknown health status: " + self.status)


def overall_status(checks: list[HealthCheck]) -> str:
    if not checks:
        return "unavailable"
    if any(c.status == "unavailable" for c in checks):
        return "unavailable"
    if any(c.status == "degraded" for c in checks):
        return "degraded"
    return "healthy"


def summarize(checks: list[HealthCheck]) -> dict:
    by_status = {s: [c.component for c in checks if c.status == s] for s in STATUSES}
    return {
        "status": overall_status(checks),
        "components": by_status,
        "details": {c.component: c.detail for c in checks},
    }
