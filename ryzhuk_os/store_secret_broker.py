"""Task-scoped secret broker.

The broker is the only control-plane boundary that turns a Vault credential
reference into a usable secret. Agents receive a short-lived handle, never
the secret value itself. The handle is single-use by default and can be revoked.

This module reuses Store.credential_secret() and Gate.check(): there is no
second vault and no second permission system.
"""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass

from .gate import Denied, Gate


@dataclass(frozen=True)
class SecretLease:
    handle: str
    credential_id: str
    agent_id: str
    task_id: str
    project_id: str
    expires_at: float
    uses_remaining: int = 1

    @property
    def expired(self) -> bool:
        return time.time() >= self.expires_at


class StoreSecretBroker:
    """Issue and redeem ephemeral secret handles under the existing Gate."""

    def __init__(self, store, gate: Gate, *, default_ttl: float = 300.0) -> None:
        if default_ttl <= 0:
            raise ValueError("default_ttl must be positive")
        self.store, self.gate, self.default_ttl = store, gate, default_ttl
        self._leases: dict[str, SecretLease] = {}
        self._lock = threading.RLock()

    def issue(
        self,
        *,
        agent: dict,
        credential_id: str,
        task_id: str,
        project_id: str,
        ttl: float | None = None,
    ) -> SecretLease:
        if not self.store.credential(credential_id):
            raise KeyError("credential not found")
        self.gate.check(
            agent, "connettori", detail=f"secret broker lease for credential {credential_id}"
        )
        lifetime = self.default_ttl if ttl is None else float(ttl)
        if lifetime <= 0:
            raise ValueError("ttl must be positive")
        lease = SecretLease(
            "sl_" + secrets.token_urlsafe(24),
            credential_id,
            str(agent.get("id", "")),
            task_id,
            project_id,
            time.time() + lifetime,
        )
        with self._lock:
            self._leases[lease.handle] = lease
        return lease

    def redeem(self, handle: str, *, agent_id: str, task_id: str, project_id: str) -> str:
        with self._lock:
            lease = self._leases.get(handle)
            if lease is None:
                raise PermissionError("unknown or already consumed secret handle")
            if lease.expired:
                self._leases.pop(handle, None)
                raise PermissionError("secret handle expired")
            if (
                lease.agent_id != agent_id
                or lease.task_id != task_id
                or lease.project_id != project_id
            ):
                raise PermissionError("secret handle scope mismatch")
            self._leases.pop(handle, None)
        secret = self.store.credential_secret(lease.credential_id)
        if not secret:
            raise PermissionError("credential has no usable secret")
        return secret

    def revoke(self, handle: str) -> bool:
        with self._lock:
            return self._leases.pop(handle, None) is not None

    def active(self) -> tuple[SecretLease, ...]:
        now = time.time()
        with self._lock:
            for key in [k for k, v in self._leases.items() if v.expires_at <= now]:
                self._leases.pop(key, None)
            return tuple(self._leases.values())


__all__ = ["Denied", "StoreSecretBroker", "SecretLease"]
