"""Concrete remote compute adapters.

These adapters are opt-in and require runtime credentials/configuration. They do
not weaken RemoteComputeLease: every operation still passes through the lease
before a provider call is made.
"""

from __future__ import annotations

import json
import os
import ssl
import urllib.request
from dataclasses import dataclass
from typing import Any

from ryzhuk_os.contracts.model_management import RemoteComputeLease
from ryzhuk_os.remote_executor import LeaseError, require_lease


class RemoteAdapterError(RuntimeError):
    pass


@dataclass(frozen=True)
class SSHConfig:
    host: str
    user: str
    port: int = 22
    known_hosts: str = ""

    @classmethod
    def from_env(cls) -> "SSHConfig":
        return cls(
            host=os.getenv("RYZHUKOS_SSH_HOST", ""),
            user=os.getenv("RYZHUKOS_SSH_USER", ""),
            port=int(os.getenv("RYZHUKOS_SSH_PORT", "22")),
            known_hosts=os.getenv("RYZHUKOS_SSH_KNOWN_HOSTS", ""),
        )


class SSHRemoteAdapter:
    """Paramiko adapter with mandatory known_hosts verification."""

    def __init__(self, config: SSHConfig) -> None:
        if (
            not config.host.strip()
            or not config.user.strip()
            or not config.known_hosts.strip()
        ):
            raise RemoteAdapterError("SSH host, user and known_hosts are required")
        try:
            import paramiko
        except ImportError as exc:
            raise RemoteAdapterError("paramiko is required for SSH execution") from exc
        self._paramiko, self.config = paramiko, config

    def run(self, lease: RemoteComputeLease, command: str) -> dict[str, Any]:
        require_lease(lease)
        if "run" not in lease.operations:
            raise LeaseError("run not permitted by this lease")
        if not command.strip():
            raise RemoteAdapterError("command is required")
        client = self._paramiko.SSHClient()
        client.load_host_keys(self.config.known_hosts)
        client.set_missing_host_key_policy(self._paramiko.RejectPolicy())
        try:
            client.connect(
                self.config.host,
                port=self.config.port,
                username=self.config.user,
                timeout=10,
            )
            stdin, stdout, stderr = client.exec_command(command, timeout=120)
            return {
                "status": "completed",
                "exit_code": stdout.channel.recv_exit_status(),
                "stdout": stdout.read().decode(errors="replace"),
                "stderr": stderr.read().decode(errors="replace"),
            }
        finally:
            client.close()


@dataclass(frozen=True)
class RunPodConfig:
    endpoint: str
    token_env: str = "RUNPOD_API_KEY"

    @classmethod
    def from_env(cls) -> "RunPodConfig":
        return cls(
            os.getenv("RYZHUKOS_RUNPOD_ENDPOINT", ""),
            os.getenv("RYZHUKOS_RUNPOD_TOKEN_ENV", "RUNPOD_API_KEY"),
        )


class RunPodAdapter:
    """Minimal RunPod GraphQL transport; workload policy remains in RyzhukOS."""

    def __init__(self, config: RunPodConfig) -> None:
        if not config.endpoint.strip():
            raise RemoteAdapterError("RunPod endpoint is required")
        token = os.getenv(config.token_env, "")
        if not token.strip():
            raise RemoteAdapterError("RunPod API token is required")
        self.endpoint, self.token = config.endpoint, token

    def graphql(
        self,
        lease: RemoteComputeLease,
        query: str,
        variables: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        require_lease(lease)
        if "run" not in lease.operations:
            raise LeaseError("run not permitted by this lease")
        if not query.strip():
            raise RemoteAdapterError("GraphQL query is required")
        body = json.dumps({"query": query, "variables": variables or {}}).encode()
        request = urllib.request.Request(
            self.endpoint,
            data=body,
            method="POST",
            headers={"Authorization": f"Bearer {
                    self.token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(
                request, timeout=30, context=ssl.create_default_context()
            ) as response:
                result = json.loads(response.read().decode())
        except Exception as exc:
            raise RemoteAdapterError("RunPod request failed") from exc
        if result.get("errors"):
            raise RemoteAdapterError("RunPod returned GraphQL errors")
        return result
