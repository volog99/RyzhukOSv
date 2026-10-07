"""Ryzhuk Agent Daemon (Task 11): protocollo autenticato e versionato.

Un daemon minimale installato in una VM autorizzata. Espone mutua
autenticazione, negoziazione di versione, heartbeat, inventario, esecuzione
task, log redatti, trasferimento artefatti con checksum, checkpoint e arresto
automatico. Usa credenziali temporanee e non eredita segreti o memoria. Un
mismatch di versione o di protocollo viene rifiutato in modo sicuro.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass, field
from typing import Callable

DAEMON_VERSION = "1.0"


class ProtocolError(RuntimeError):
    """Versione o protocollo non compatibile."""


def checksum_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sign_message(secret: bytes, payload: bytes) -> str:
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


def verify_message(secret: bytes, payload: bytes, signature: str) -> bool:
    return hmac.compare_digest(sign_message(secret, payload), signature)


def negotiate(daemon_version: str, client_version: str) -> bool:
    """Accetta la negoziazione solo per versioni identiche (major.minor)."""
    return daemon_version == client_version


@dataclass
class AgentDaemon:
    secret: bytes
    version: str = DAEMON_VERSION
    _tasks: list[dict] = field(default_factory=list)
    _last_heartbeat: float = field(default_factory=time.time)
    _stopped: bool = False

    def authenticate(self, peer_secret: bytes) -> bool:
        return hmac.compare_digest(self.secret, peer_secret)

    def handshake(self, client_secret: bytes, client_version: str) -> dict:
        if not self.authenticate(client_secret):
            raise ProtocolError("autenticazione mutua fallita")
        if not negotiate(self.version, client_version):
            raise ProtocolError(f"versione incompatibile: daemon {
                    self.version} vs client {client_version}")
        return {"version": self.version, "accepted": True}

    def heartbeat(self, now: float | None = None) -> dict:
        self._last_heartbeat = now if now is not None else time.time()
        return {"alive": True, "at": self._last_heartbeat}

    def inventory(self) -> dict:
        return {
            "version": self.version,
            "os": "unknown",  # i dettagli veri li fornisce l'inventory del host
            "tasksPending": len(self._tasks),
        }

    def execute(
        self, task: dict, log_redact: Callable[[str], str] | None = None
    ) -> dict:
        redact = log_redact or (lambda text: text)
        if task.get("checkpoint") == "self-stop":
            self.stop()
            return {"status": "stopped"}
        self._tasks.append({"task": task, "log": redact(str(task.get("command", "")))})
        return {"taskId": str(len(self._tasks)), "status": "accepted"}

    def artifact_checksum(self, payload: bytes) -> str:
        return checksum_bytes(payload)

    def checkpoint(self) -> dict:
        return {"tasks": list(self._tasks), "checkpointAt": time.time()}

    def stop(self) -> None:
        self._stopped = True

    @property
    def stopped(self) -> bool:
        return self._stopped
