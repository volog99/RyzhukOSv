"""Lease manager: macchina a stati, budget e idempotency (Task 7).

Applica la macchina a stati di `contracts.compute.ComputeLease`, vincola il
budget, la scadenza e le operazioni consentite, e rende idempotenti le
transizioni ripetute (stesso stato = nessun effetto, non un errore).

La persistenza è **opzionale e iniettata**: se riceve un `store` (lo `Store` di
Ryzhuk OS, o qualunque oggetto con `save_lease`/`leases`), ogni scrittura viene
rispecchiata su SQLite. Senza store il manager resta in memoria, esattamente
come prima: i test di contratto non toccano il database.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.compute import ComputeLease, LeaseState


class LeaseManager:
    def __init__(self, store: Any = None) -> None:
        self._leases: dict[str, ComputeLease] = {}
        self._store = store
        if store is not None:
            self._restore()

    # -- persistenza ------------------------------------------------------

    def _restore(self) -> None:
        """Rilegge le lease salvate: un riavvio non perde la sorveglianza."""
        rows = getattr(self._store, "leases", None)
        if not callable(rows):
            return
        try:
            saved = rows()
        except Exception:  # noqa: BLE001 - uno store rotto non blocca l'avvio
            return
        for lease in saved or ():
            if isinstance(lease, ComputeLease):
                self._leases[lease.id] = lease

    def _persist(self, lease: ComputeLease) -> None:
        save = getattr(self._store, "save_lease", None)
        if not callable(save):
            return
        try:
            save(lease)
        except Exception:  # noqa: BLE001 - la persistenza è un di più, mai un muro
            pass

    # -- API ---------------------------------------------------------------

    def put(self, lease: ComputeLease) -> None:
        self._leases[lease.id] = lease
        self._persist(lease)

    def get(self, lease_id: str) -> ComputeLease | None:
        return self._leases.get(lease_id)

    def all(self) -> list[ComputeLease]:
        return list(self._leases.values())

    def transition(self, lease_id: str, target: LeaseState) -> ComputeLease:
        lease = self._leases.get(lease_id)
        if lease is None:
            raise ContractValidationError(f"lease sconosciuta: {lease_id}")
        if lease.state == target:
            # idempotenza: ri-transizione allo stesso stato non è un errore
            return lease
        updated = lease.transition(target)
        self._leases[lease_id] = updated
        self._persist(updated)
        return updated

    def assert_within_budget(self, lease: ComputeLease, spent_usd: Decimal) -> None:
        if spent_usd > lease.budget_usd:
            raise ContractValidationError(f"budget superato: {spent_usd} su {
                    lease.budget_usd}")
