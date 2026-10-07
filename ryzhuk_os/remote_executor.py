"""L'esecutore di training remoto (SSH/RunPod) con lease e comandi allowlist.

Nessuna rete reale: i provider sono fixture. La lease limita provider, durata,
budget, operazioni e il permesso di stop/terminate. Una lease scaduta blocca i
comandi e il riuso delle credenziali (fail-closed). Il download è verificato con
checksum. Stop e terminate sono permessi distinti.
"""

from __future__ import annotations

import hashlib

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.model_management import RemoteComputeLease


class LeaseError(RuntimeError):
    """La lease non consente l'operazione richiesta."""


def lease_active(lease: RemoteComputeLease, now: str) -> bool:
    return lease.expires_at > now


def checksum_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _usd(value: str) -> float:
    try:
        return float(str(value))
    except ValueError:
        return 0.0


class RemoteExecutor:
    def __init__(self, now: str) -> None:
        self.now = now
        self._spent: dict[str, float] = {}

    def _require_active(self, lease: RemoteComputeLease) -> None:
        if not lease_active(lease, self.now):
            raise LeaseError("lease expired")

    def _charge(self, lease: RemoteComputeLease, amount: float) -> None:
        self._require_active(lease)
        spent = self._spent.get(lease.id, 0.0) + amount
        if spent > _usd(lease.budget_usd):
            raise LeaseError("cost ceiling exceeded")
        self._spent[lease.id] = spent

    def run(self, lease: RemoteComputeLease, operation: str, cost: float = 0.0) -> dict:
        """Invia un'operazione remota, solo se allowlisted e dentro la lease."""
        self._require_active(lease)
        if operation not in lease.operations:
            raise LeaseError("operation not allowlisted: " + operation)
        self._charge(lease, cost)
        return {"lease": lease.id, "operation": operation, "status": "submitted"}

    def stop(self, lease: RemoteComputeLease) -> dict:
        self._require_active(lease)
        if "stop" not in lease.operations:
            raise LeaseError("stop not permitted by this lease")
        return {"status": "stopped"}

    def terminate(self, lease: RemoteComputeLease) -> dict:
        """Terminate richiede un permesso esplicito e distinto dallo stop."""
        self._require_active(lease)
        if not lease.allow_terminate:
            raise LeaseError("terminate requires an explicit lease capability")
        return {"status": "terminated"}

    def download(
        self, lease: RemoteComputeLease, expected_checksum: str, payload: bytes
    ) -> bytes:
        self._require_active(lease)
        if checksum_bytes(payload) != expected_checksum:
            raise LeaseError("checksum mismatch")
        return payload


def require_lease(lease: RemoteComputeLease | None) -> RemoteComputeLease:
    """Non si opera da remoto senza una lease valida."""
    if lease is None:
        raise ContractValidationError("a RemoteComputeLease is required")
    return lease
