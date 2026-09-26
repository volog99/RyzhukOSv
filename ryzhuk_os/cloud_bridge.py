"""Cloud Bridge (Incremento 9): adapter opzionali per il cloud controllato.

La sezione 13 della specifica descrive un cloud controllato opzionale — gateway
provider, workflow durevoli, code, telemetria e worker elastici, con
PostgreSQL/Redis/Vault/LiteLLM e integrazione Fastify. La versione locale non
importa alcuna dipendenza cloud: qui ci sono soltanto le interfacce (protocolli)
che un adapter reale deve soddisfare, una configurazione disattivata per default
e un'identita' di workload con token brevi generata in locale. Il locale esce
verso il cloud, non apre porte inbound.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from typing import Protocol

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.events import EventEnvelope


@dataclass(frozen=True)
class CloudBridgeConfig:
    enabled: bool = False
    postgres_dsn: str = ""
    redis_url: str = ""
    vault_addr: str = ""
    litellm_enabled: bool = False
    workload_token_ttl: float = 300.0

    def __post_init__(self) -> None:
        if self.workload_token_ttl <= 0:
            raise ValueError("workload_token_ttl must be positive")

    @property
    def local_first(self) -> bool:
        return not self.enabled


@dataclass(frozen=True)
class WorkloadIdentity:
    name: str
    namespace: str
    token: str
    expires_at: float

    def expired(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        return now >= self.expires_at


def mint_identity(
    name: str, namespace: str, ttl: float, now: float | None = None
) -> WorkloadIdentity:
    """Un'identita' di workload con token breve, senza rete ne' chiavi persistenti."""
    now = time.monotonic() if now is None else now
    return WorkloadIdentity(
        name=name,
        namespace=namespace,
        token=secrets.token_urlsafe(32),
        expires_at=now + ttl,
    )


class CloudQueue(Protocol):
    """L'interfaccia di una coda cloud: stesse semantica degli eventi locali."""

    def enqueue(self, work_order_id: str, priority: int, payload: dict) -> str: ...

    def dequeue(self) -> dict | None: ...


class SecretStore(Protocol):
    """L'interfaccia di un vault cloud: lettura e scrittura di segreti con audit."""

    def read(self, path: str) -> str: ...

    def write(self, path: str, secret: str) -> None: ...


def event_parity(event: EventEnvelope) -> bool:
    """Un evento rispetta la semantica comune locale/cloud (CloudEvents-compatibile).

    Due verifiche, in quest'ordine:

    1. i campi obbligatori dell'envelope interno sono valorizzati;
    2. se l'evento è **trasferibile** (ha `dataschema`, obbligatorio nel formato
       comune) allora il giro `to_cloudevent` → `from_cloudevent` deve restituire
       l'evento identico. Un evento senza `dataschema` resta valido all'interno di
       Ryzhuk OS (com'era nella 1.0): la parità verifica il giro quando il
       trasferimento è possibile, e `to_cloudevent` è il punto che pretende
       `dataschema` con un errore esplicito.
    """
    if not all(
        (
            event.specversion,
            event.event_type,
            event.id,
            event.time,
            event.source,
            event.subject,
        )
    ):
        return False
    try:
        payload = event.to_cloudevent()
    except ContractValidationError:
        # Non trasferibile (per esempio `dataschema` vuoto): la parità sul
        # formato interno è comunque rispettata.
        return event.dataschema.strip() == ""
    return EventEnvelope.from_cloudevent(payload) == event
