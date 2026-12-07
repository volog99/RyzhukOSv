"""Secret Broker boundary: agents get opaque handles, never secret values."""

from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass
from typing import Callable

from ryzhuk_os.contracts.control_plane import AccessGrant

from .local_vault import CredentialUseIntent, LocalAccessVault


@dataclass(frozen=True)
class SecretHandle:
    id: str
    credential_id: str
    grant_id: str
    expires_at: str


class SecretBroker:
    def __init__(self, vault: LocalAccessVault, capability_manager) -> None:
        self.vault = vault
        self.capabilities = capability_manager
        self._handles: dict[str, SecretHandle] = {}
        self._lock = threading.RLock()

    def issue_handle(
        self,
        grant: AccessGrant,
        *,
        credential_id: str,
        origin: str,
        field_purpose: str,
        action: str,
        agent_id: str,
        task_id: str,
    ) -> SecretHandle:
        current = self.capabilities.check(grant.grant_id, agent_id=agent_id, task_id=task_id)
        if current != grant:
            raise PermissionError("grant is not the issued capability")
        if grant.action.value != "use" or grant.capability != "connettori":
            raise PermissionError("grant does not authorize credential use")
        if grant.secretless is not True:
            raise PermissionError("secret broker accepts only secretless grants")
        if grant.resource_id != credential_id:
            raise PermissionError("grant resource does not match credential")
        self.vault.use(
            CredentialUseIntent(
                credential_id=credential_id,
                origin=origin,
                field_purpose=field_purpose,
                action=action,
            )
        )
        handle = SecretHandle(
            id="secret_" + secrets.token_urlsafe(18),
            credential_id=credential_id,
            grant_id=grant.grant_id,
            expires_at=grant.expires_at,
        )
        with self._lock:
            self._handles[handle.id] = handle
        return handle

    def use(
        self,
        handle: SecretHandle,
        *,
        agent_id: str,
        task_id: str,
        origin: str,
        field_purpose: str,
        action: str,
        consumer: Callable[[str], object],
    ) -> object:
        with self._lock:
            if self._handles.get(handle.id) != handle:
                raise PermissionError("unknown, revoked or consumed secret handle")
            # Consume before validation/callback: failed attempts cannot replay it.
            self._handles.pop(handle.id)
        current = self.capabilities.check(handle.grant_id, agent_id=agent_id, task_id=task_id)
        if current is None or current.expires_at != handle.expires_at:
            raise PermissionError("secret handle is no longer valid")
        self.vault.use(
            CredentialUseIntent(
                credential_id=handle.credential_id,
                origin=origin,
                field_purpose=field_purpose,
                action=action,
            )
        )
        secret = self.vault._entries[handle.credential_id][1]
        return consumer(secret)

    def revoke(self, handle_id: str) -> None:
        with self._lock:
            self._handles.pop(handle_id, None)
