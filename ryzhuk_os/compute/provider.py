"""Provider e registry del Compute Broker (Task 7).

Un provider è un adapter che sa quotare, provisionare e controllare una risorsa.
Il registry mantiene i provider per nome e non simula mai un provisioning
riuscito: un backend assente o non disponibile dichiara `ComponentStatus.UNAVAILABLE`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol, runtime_checkable

from ryzhuk_os.contracts.compute import (
    ComponentStatus,
    ComputeOffer,
    ComputeRequest,
)


class ProviderError(RuntimeError):
    """Un provider che non può soddisfare la richiesta, con un motivo."""


@runtime_checkable
class ComputeProvider(Protocol):
    name: str

    def availability(self) -> ComponentStatus: ...

    def quote(self, request: ComputeRequest) -> ComputeOffer: ...

    def provision(self, request: ComputeRequest, offer: ComputeOffer) -> str: ...


@dataclass
class ProviderRegistry:
    providers: dict[str, ComputeProvider] = field(default_factory=dict)

    def register(self, provider: ComputeProvider) -> None:
        self.providers[provider.name] = provider

    def names(self) -> list[str]:
        return sorted(self.providers)

    def get(self, name: str) -> ComputeProvider | None:
        return self.providers.get(name)

    def available(self) -> list[str]:
        return [
            name
            for name, provider in self.providers.items()
            if provider.availability() == ComponentStatus.AVAILABLE
        ]


def estimated_total(hourly: Decimal, duration_hours: float) -> Decimal:
    """Costo totale stimato = tariffa oraria × durata (mai negativo, mai fittizio)."""
    return Decimal(hourly) * Decimal(str(max(0.0, duration_hours)))
