"""Budget, watchdog e pulizia risorse (Task 13).

Traccia costi stimati/effettivi (orari e totali), scadenza, idle e stato di
fatturazione. Il watchdog è remoto e indipendente dal client: una
disconnessione locale non lascia una risorsa cloud senza controllo. `stop` e
`terminate` restano distinti; la terminazione incerta mantiene l'allarme
`termination_unconfirmed`.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Callable

from ryzhuk_os.contracts.compute import BillingState, LeaseState


@dataclass
class CostTracker:
    hourly_usd: Decimal = Decimal("0")
    elapsed_hours: float = 0.0
    billed_usd: Decimal = Decimal("0")
    billing_state: BillingState = BillingState.ESTIMATED

    @property
    def estimated_total_usd(self) -> Decimal:
        return self.hourly_usd * Decimal(str(self.elapsed_hours))

    def record_billing(self, billed: Decimal) -> None:
        self.billed_usd = billed
        self.billing_state = BillingState.ACCRUING

    def finalize(self) -> None:
        self.billing_state = BillingState.FINALIZED


@dataclass
class Watchdog:
    """Sorveglia una lease in modo indipendente dal client (nessun legame UI)."""

    budget_usd: Decimal
    deadline: float
    idle_timeout: float
    _now: float = field(default_factory=time.time)

    def check(self, cost: CostTracker, idle_since: float | None = None) -> LeaseState:
        """Ritorna lo stato da applicare: running, stop o termination_unconfirmed."""
        if self._over_budget(cost):
            return LeaseState.TERMINATION_UNCONFIRMED
        if self._past_deadline():
            return LeaseState.TERMINATION_UNCONFIRMED
        if idle_since is not None and (self._now - idle_since) > self.idle_timeout:
            # idle: stop (non terminate), la risorsa resta recuperabile.
            return LeaseState.SUSPENDED
        return LeaseState.RUNNING

    def _over_budget(self, cost: CostTracker) -> bool:
        total = max(cost.estimated_total_usd, cost.billed_usd)
        return total >= self.budget_usd

    def _past_deadline(self) -> bool:
        return self._now >= self.deadline


class ResidueScanner:
    """Verifica che dopo una terminazione non restino risorse residue."""

    def __init__(self):
        self._leaks: list[str] = []

    def scan(self, provider_check: Callable[[str], bool], lease_id: str) -> bool:
        """True se il provider conferma zero risorse residue per la lease.

        ``provider_check`` ritorna True se trova risorse residue (leak).
        """
        residue = provider_check(lease_id)
        if residue:
            self._leaks.append(lease_id)
            return False
        return True

    def leaked(self) -> list[str]:
        return list(self._leaks)
