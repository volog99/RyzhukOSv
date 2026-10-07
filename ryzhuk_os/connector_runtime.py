"""Runtime admission and execution facade for governed connectors."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Protocol

from .connector_governance import ConnectorGovernance, ConnectorState


class ConnectorRuntimeError(RuntimeError):
    pass


class ConnectorAdapter(Protocol):
    def call(self, operation: str, payload: dict[str, Any]) -> dict[str, Any]: ...


@dataclass(frozen=True)
class ConnectorCall:
    connector_id: str
    operation: str
    payload: dict[str, Any]
    agent_id: str
    risk_level: str = "low"


class ConnectorRuntime:
    """Turns admission metadata into an executable capability boundary.

    Adapters are injected by the host; this class never imports or executes
    third-party connector code. Production write/delete/admin capabilities
    remain denied unless explicitly admitted by policy.
    """

    def __init__(
        self,
        governance: ConnectorGovernance,
        *,
        production: bool = False,
        audit: Callable[[dict[str, Any]], None] | None = None,
    ):
        self.governance = governance
        self.production = production
        self._audit = audit
        self._adapters: dict[str, ConnectorAdapter] = {}

    def register_adapter(self, connector_id: str, adapter: ConnectorAdapter) -> None:
        item = self.governance.get(connector_id)
        if item.state is not ConnectorState.APPROVED:
            raise ConnectorRuntimeError("connector is not approved")
        self._adapters[connector_id] = adapter

    def call(self, request: ConnectorCall) -> dict[str, Any]:
        item = self.governance.get(request.connector_id)
        if item.state is not ConnectorState.APPROVED:
            raise ConnectorRuntimeError("connector is not admitted")
        if request.risk_level not in {"low", "medium", "high", "critical"}:
            raise ConnectorRuntimeError("invalid risk level")
        forbidden = {"write", "delete", "deploy", "admin", "privileged"}
        declared = set(item.manifest.capabilities)
        if request.operation in forbidden and request.operation not in declared:
            raise ConnectorRuntimeError("operation is not declared by connector")
        if self.production and request.operation in forbidden:
            raise ConnectorRuntimeError(
                "production connector writes are denied by default"
            )
        adapter = self._adapters.get(request.connector_id)
        if adapter is None:
            raise ConnectorRuntimeError("no runtime adapter registered")
        result = dict(adapter.call(request.operation, dict(request.payload)))
        if self._audit:
            self._audit(
                {
                    "event": "connector.call",
                    "connector": request.connector_id,
                    "operation": request.operation,
                    "agent": request.agent_id,
                }
            )
        return result
