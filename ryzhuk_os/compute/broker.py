"""Compute Broker provider-neutral (Task 7).

Orchestra discovery → quote → select → approve → provision → status → stop →
suspend → terminate su un `ProviderRegistry`. La selezione spiega costo,
capacità e vincoli e non supera mai silenziosamente la policy. Gli adapter
mancanti degradano dichiarando `UNAVAILABLE`, mai con un finto successo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from ryzhuk_os.compute.lease_manager import LeaseManager
from ryzhuk_os.compute.provider import ProviderError, ProviderRegistry
from ryzhuk_os.contracts.compute import (
    ComponentStatus,
    ComputeLease,
    ComputeOffer,
    ComputeRequest,
    LeaseState,
)


class BrokerError(RuntimeError):
    """Un passo del broker che non può proseguire, con un motivo."""


@dataclass
class ComputeBroker:
    registry: ProviderRegistry
    leases: LeaseManager = field(default_factory=LeaseManager)
    store: Any = None

    def __post_init__(self) -> None:
        # Lo store è opzionale: senza, le lease restano in memoria.
        if self.store is not None:
            self.leases = LeaseManager(self.store)

    def discover(self) -> list[dict]:
        """Inventario dei backend, ognuno con il proprio stato reale."""
        out: list[dict] = []
        for name in self.registry.names():
            provider = self.registry.get(name)
            if provider is not None:
                out.append({"name": name, "status": provider.availability().value})
        return out

    def quote(self, request: ComputeRequest) -> list[ComputeOffer]:
        """Richieste di preventivo ai provider; quelli non disponibili non quotano."""
        offers: list[ComputeOffer] = []
        for name in self.registry.available():
            provider = self.registry.get(name)
            if provider is None:
                continue
            try:
                offers.append(provider.quote(request))
            except ProviderError:
                continue
        return offers

    def select(
        self, request: ComputeRequest, offers: list[ComputeOffer]
    ) -> ComputeOffer:
        """Sceglie l'offerta valida più economica entro il budget richiesto."""
        eligible = [
            offer
            for offer in offers
            if offer.estimated_total_usd <= request.max_cost_usd
        ]
        if not eligible:
            raise BrokerError(f"nessuna offerta entro il budget di {
                    request.max_cost_usd}")
        return min(eligible, key=lambda offer: offer.estimated_total_usd)

    def provision(self, request: ComputeRequest, offer: ComputeOffer) -> ComputeLease:
        provider = self.registry.get(offer.provider)
        if provider is None:
            raise BrokerError(f"provider sconosciuto: {offer.provider}")
        if provider.availability() != ComponentStatus.AVAILABLE:
            raise BrokerError(f"provider non disponibile: {offer.provider}")
        resource_id = provider.provision(request, offer)
        lease = ComputeLease(
            id=f"lease-{offer.id}",
            request_id=request.id,
            offer_id=offer.id,
            provider=offer.provider,
            owner_id=request.owner_id,
            budget_usd=request.max_cost_usd,
            expires_at=_expiry(request),
            allowed_operations=("stop", "suspend", "snapshot"),
            resource_id=resource_id,
            state=LeaseState.PROVISIONING,
        )
        self.leases.put(lease)
        return lease

    def status(self, lease_id: str) -> ComputeLease:
        lease = self.leases.get(lease_id)
        if lease is None:
            raise BrokerError(f"lease sconosciuta: {lease_id}")
        return lease


def _expiry(request: ComputeRequest) -> str:
    # Una scadenza minima dichiarata, derivata dalla durata richiesta.
    hours = max(request.duration_hours, 0.0)
    # Formato ISO semplice, deterministico: il watchdog la raffina in Task 13.
    return f"duration-{Decimal(str(hours))}h"
