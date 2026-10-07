"""Cloud Bridge: production-ready optional adapters with fail-closed activation."""

from __future__ import annotations

import json
import os
import secrets
import ssl
import time
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.events import EventEnvelope


class CloudBridgeError(RuntimeError):
    pass


class CloudDependencyUnavailable(CloudBridgeError):
    pass


class CloudConfigurationError(CloudBridgeError):
    pass


@dataclass(frozen=True)
class CloudBridgeConfig:
    enabled: bool = False
    postgres_dsn: str = ""
    redis_url: str = ""
    vault_addr: str = ""
    litellm_url: str = ""
    workload_identity: str = ""
    vault_token_env: str = "VAULT_TOKEN"
    workload_token_ttl: float = 300.0

    def __post_init__(self) -> None:
        if self.workload_token_ttl <= 0:
            raise ValueError("workload_token_ttl must be positive")

    @classmethod
    def from_env(cls) -> "CloudBridgeConfig":
        return cls(
            enabled=os.getenv("RYZHUKOS_CLOUD_ENABLED", "").lower()
            in {"1", "true", "yes"},
            postgres_dsn=os.getenv("RYZHUKOS_POSTGRES_DSN", ""),
            redis_url=os.getenv("RYZHUKOS_REDIS_URL", ""),
            vault_addr=os.getenv("RYZHUKOS_VAULT_ADDR", ""),
            litellm_url=os.getenv("RYZHUKOS_LITELLM_URL", ""),
            workload_identity=os.getenv("RYZHUKOS_WORKLOAD_IDENTITY", ""),
            vault_token_env=os.getenv("RYZHUKOS_VAULT_TOKEN_ENV", "VAULT_TOKEN"),
        )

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
        return (time.monotonic() if now is None else now) >= self.expires_at


def mint_identity(
    name: str, namespace: str, ttl: float, now: float | None = None
) -> WorkloadIdentity:
    if not name.strip() or not namespace.strip():
        raise CloudConfigurationError(
            "workload identity name and namespace are required"
        )
    now = time.monotonic() if now is None else now
    return WorkloadIdentity(name, namespace, secrets.token_urlsafe(32), now + ttl)


class CloudQueue(Protocol):
    def enqueue(self, work_order_id: str, priority: int, payload: dict) -> str: ...

    def dequeue(self) -> dict | None: ...


class SecretStore(Protocol):
    def read(self, path: str) -> str | None: ...
    def write(self, path: str, secret: str) -> None: ...


class PostgresHealth:
    def __init__(self, dsn: str) -> None:
        if not dsn.strip():
            raise CloudConfigurationError("PostgreSQL DSN is not configured")
        try:
            import psycopg
        except ImportError as exc:
            raise CloudDependencyUnavailable("install psycopg for PostgreSQL") from exc
        self._psycopg, self.dsn = psycopg, dsn

    def check(self) -> bool:
        with self._psycopg.connect(self.dsn, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                return cur.fetchone() == (1,)


class RedisCloudQueue:
    def __init__(self, url: str) -> None:
        if not url.strip():
            raise CloudConfigurationError("Redis URL is not configured")
        try:
            import redis
        except ImportError as exc:
            raise CloudDependencyUnavailable("install redis for Redis") from exc
        self._redis = redis.Redis.from_url(url, decode_responses=True)

    def enqueue(self, work_order_id: str, priority: int, payload: dict) -> str:
        item = {
            "work_order_id": work_order_id,
            "priority": priority,
            "payload": payload,
        }
        raw = json.dumps(item, separators=(",", ":"), sort_keys=True)
        self._redis.rpush("ryzhukos:work", raw)
        return raw

    def dequeue(self) -> dict | None:
        raw = self._redis.lpop("ryzhukos:work")
        return json.loads(raw) if raw else None


class VaultCloudStore:
    def __init__(self, addr: str, token: str) -> None:
        if not addr.strip() or not token.strip():
            raise CloudConfigurationError("Vault address and token are required")
        self.addr, self.token = addr.rstrip("/"), token

    def _request(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(
            self.addr + path,
            data=data,
            method=method,
            headers={"X-Vault-Token": self.token, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(
                request, timeout=10, context=ssl.create_default_context()
            ) as response:
                return json.loads(response.read().decode())
        except Exception as exc:
            raise CloudBridgeError("Vault request failed") from exc

    def read(self, path: str) -> str | None:
        data = (
            self._request("GET", f"/v1/secret/data/{path.lstrip('/')}")
            .get("data", {})
            .get("data", {})
        )
        value = data.get("value")
        return str(value) if value is not None else None

    def write(self, path: str, secret: str) -> None:
        self._request(
            "POST", f"/v1/secret/data/{path.lstrip('/')}", {"data": {"value": secret}}
        )


class LiteLLMCloudGateway:
    def __init__(self, base_url: str) -> None:
        if not base_url.strip():
            raise CloudConfigurationError("LiteLLM URL is not configured")
        self.base_url = base_url.rstrip("/")

    def chat(
        self, model: str, messages: list[dict[str, str]], token: str
    ) -> dict[str, Any]:
        if not token.strip():
            raise CloudConfigurationError("LiteLLM token is required")
        body = json.dumps({"model": model, "messages": messages}).encode()
        request = urllib.request.Request(
            self.base_url + "/v1/chat/completions",
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(
                request, timeout=120, context=ssl.create_default_context()
            ) as response:
                return json.loads(response.read().decode())
        except Exception as exc:
            raise CloudBridgeError("LiteLLM request failed") from exc


def event_parity(event: EventEnvelope) -> bool:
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
        return event.dataschema.strip() == ""
    return EventEnvelope.from_cloudevent(payload) == event
