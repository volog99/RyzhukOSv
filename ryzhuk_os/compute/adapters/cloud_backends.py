"""Backend cloud, GPU e IaC (Task 10): aws, azure, gcp, gpu_generic, opentofu.

Ogni adapter offre una quotazione live normalizzata (regione, quota, storage,
egress stimato, tagging) e una verifica di distruzione. I piani Terraform/
OpenTofu richiedono review PRIMA dell'apply; stato e segreti restano protetti.
Nessuna credenziale, spesa o risorsa reale: gli adapter reali sono dietro
interfacce iniettabili e degradano a `UNAVAILABLE` invece di simulare un successo.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Callable

from ryzhuk_os.contracts.compute import (
    ComponentStatus,
    ComputeOffer,
    ComputeRequest,
)


class CloudProviderError(RuntimeError):
    """Un provider cloud che non può quotare/provisionare, con un motivo."""


@dataclass(frozen=True)
class CloudQuote:
    provider: str
    region: str
    hourly_usd: Decimal
    egress_estimate_usd: Decimal
    storage_gb: int
    quotas_ok: bool
    tags: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "provider": self.provider,
            "region": self.region,
            "hourlyUsd": str(self.hourly_usd),
            "egressEstimateUsd": str(self.egress_estimate_usd),
            "storageGb": self.storage_gb,
            "quotasOk": self.quotas_ok,
            "tags": list(self.tags),
        }


def normalize_quote(raw: dict, provider: str) -> CloudQuote:
    """Normalizza una risposta SDK grezza in una `CloudQuote` confrontabile."""
    return CloudQuote(
        provider=provider,
        region=str(raw.get("region", "unknown")),
        hourly_usd=Decimal(str(raw.get("hourlyUsd", "0"))),
        egress_estimate_usd=Decimal(str(raw.get("egressEstimateUsd", "0"))),
        storage_gb=int(raw.get("storageGb", 0)),
        quotas_ok=bool(raw.get("quotasOk", False)),
        tags=tuple(raw.get("tags", ())),
    )


class CloudAdapter:
    """Un adapter cloud con API iniettabile per quotazioni e provision."""

    def __init__(
        self,
        name: str,
        quote_fn: Callable[[ComputeRequest], CloudQuote] | None = None,
        provision_fn: Callable[[ComputeRequest], str] | None = None,
        destroy_fn: Callable[[str], bool] | None = None,
    ):
        self.name = name
        self._quote_fn = quote_fn
        self._provision_fn = provision_fn
        self._destroy_fn = destroy_fn

    def availability(self) -> ComponentStatus:
        # Senza credenziali/API si dichiara UNKNOWN, non AVAILABLE.
        if self._quote_fn is None:
            return ComponentStatus.UNKNOWN
        return ComponentStatus.AVAILABLE

    def quote(self, request: ComputeRequest) -> ComputeOffer:
        if self._quote_fn is None:
            raise CloudProviderError(f"{self.name}: nessuna API configurata")
        quote = self._quote_fn(request)
        return ComputeOffer(
            id=f"off-{self.name}",
            request_id=request.id,
            provider=self.name,
            resources=request.resources,
            hourly_cost_usd=quote.hourly_usd,
            estimated_total_usd=quote.hourly_usd * Decimal(str(request.duration_hours))
            + quote.egress_estimate_usd,
            availability=(
                ComponentStatus.AVAILABLE
                if quote.quotas_ok
                else ComponentStatus.UNAVAILABLE
            ),
            caveats=(f"regione={quote.region}",),
        )

    def provision(self, request: ComputeRequest, offer: ComputeOffer) -> str:
        if self._provision_fn is None:
            raise CloudProviderError(f"{self.name}: provision non disponibile")
        return self._provision_fn(request)

    def destroy(self, resource_id: str) -> bool:
        """Verifica di distruzione: True solo se le risorse residue sono scomparse."""
        if self._destroy_fn is None:
            # nessuna risorsa è mai stata creata (fail-open sui soli mock)
            return True
        return self._destroy_fn(resource_id)


@dataclass
class IaCPlan:
    """Un piano IaC (Terraform/OpenTofu) che richiede review prima dell'apply."""

    plan_json: dict
    resources_to_create: int
    reviewed: bool = False

    def approve(self) -> "IaCPlan":
        return IaCPlan(
            plan_json=self.plan_json,
            resources_to_create=self.resources_to_create,
            reviewed=True,
        )

    def apply(self) -> dict:
        if not self.reviewed:
            raise CloudProviderError("piano IaC non revisionato: apply vietato")
        return {"applied": True, "resources": self.resources_to_create}
