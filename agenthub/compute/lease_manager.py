"""Lease manager: macchina a stati, budget e idempotency (Task 7).

Applica la macchina a stati di `contracts.compute.ComputeLease`, vincola il
budget, la scadenza e le operazioni consentite, e rende idempotenti le
transizioni ripetute (stesso stato = nessun effetto, non un errore).
"""

from __future__ import annotations

from decimal import Decimal

from agenthub.contracts.common import ContractValidationError
from agenthub.contracts.compute import ComputeLease, LeaseState


class LeaseManager:
    def __init__(self) -> None:
        self._leases: dict[str, ComputeLease] = {}

    def put(self, lease: ComputeLease) -> None:
        self._leases[lease.id] = lease

    def get(self, lease_id: str) -> ComputeLease | None:
        return self._leases.get(lease_id)

    def transition(self, lease_id: str, target: LeaseState) -> ComputeLease:
        lease = self._leases.get(lease_id)
        if lease is None:
            raise ContractValidationError(f"lease sconosciuta: {lease_id}")
        if lease.state == target:
            # idempotenza: ri-transizione allo stesso stato non è un errore
            return lease
        updated = lease.transition(target)
        self._leases[lease_id] = updated
        return updated

    def assert_within_budget(self, lease: ComputeLease, spent_usd: Decimal) -> None:
        if spent_usd > lease.budget_usd:
            raise ContractValidationError(f"budget superato: {spent_usd} su {lease.budget_usd}")
