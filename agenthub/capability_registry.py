"""Il Capability Registry: manifest, quarantena e lease dei tool.

La sezione 10 descrive quattro classi di tool e un manifest obbligatorio; qui si
registrano i tool, un aggiornamento o un sorgente non verificato torna in
quarantena e ogni invocazione passa da un lease di capacita. La rete resta
deny-by-default, gli effetti esterni sensibili richiedono consenso esplicito e
ogni registrazione e completa ma priva di segreti.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import Enum

from agenthub.contracts.common import ContractValidationError, require_text, utc_now
from agenthub.contracts.security import CapabilityLease
from agenthub.contracts.work_order import RiskLevel
from agenthub.model_gateway import CAPABILITY_ALIASES
from agenthub.resilience import CircuitRegistry


class ToolClass(str, Enum):
    CORE_TRUSTED = "core-trusted"
    OFFICE_PACK = "office-pack"
    PROJECT_PACK = "project-pack"
    QUARANTINE = "quarantine"


@dataclass(frozen=True)
class ToolManifest:
    name: str
    version: str
    author: str
    signature: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    required_capabilities: tuple[str, ...]
    network: bool = False
    filesystem: bool = False
    needs_secrets: bool = False
    side_effects: tuple[str, ...] = ()
    reversible: bool = False
    timeout_seconds: int = 30
    rate_limit_per_minute: int = 0
    license: str = ""
    tests: tuple[str, ...] = ()
    risk_class: RiskLevel = RiskLevel.LOW
    data_collected: tuple[str, ...] = ()
    tool_class: ToolClass = ToolClass.QUARANTINE

    def __post_init__(self):
        require_text("name", self.name)
        require_text("version", self.version)
        require_text("author", self.author)
        require_text("signature", self.signature)
        if not self.inputs or not self.outputs:
            raise ContractValidationError("a tool manifest needs inputs and outputs")
        unknown = [item for item in self.required_capabilities if item not in CAPABILITY_ALIASES]
        if unknown:
            raise ContractValidationError("unknown required capability: " + ", ".join(unknown))
        if self.timeout_seconds <= 0:
            raise ContractValidationError("timeout_seconds must be positive")
        if self.rate_limit_per_minute < 0:
            raise ContractValidationError("rate_limit_per_minute must be non-negative")


class CapabilityRegistry:
    """Registro dei tool: manifest, promozione, quarantena e audit."""

    def __init__(self) -> None:
        self._manifests: dict[str, ToolManifest] = {}
        self._audit: list[dict] = []
        self._breakers = CircuitRegistry()

    def register(self, manifest: ToolManifest) -> None:
        self._manifests[manifest.name] = manifest
        self.log("register", manifest.name, manifest.version)

    def get(self, name: str) -> ToolManifest:
        try:
            return self._manifests[name]
        except KeyError as error:
            raise ContractValidationError("unknown tool: " + str(name)) from error

    def update(self, manifest: ToolManifest) -> None:
        """Un aggiornamento torna in quarantena finche non viene riverificato."""
        if manifest.name not in self._manifests:
            raise ContractValidationError("unknown tool: " + manifest.name)
        self._manifests[manifest.name] = replace(manifest, tool_class=ToolClass.QUARANTINE)
        self.log("update-quarantine", manifest.name, manifest.version)

    def quarantine(self, name: str, reason: str) -> None:
        if not (reason or "").strip():
            raise ContractValidationError("a quarantine needs a reason")
        current = self.get(name)
        self._manifests[name] = replace(current, tool_class=ToolClass.QUARANTINE)
        self.log("quarantine", name, reason)

    def promote(self, name: str, tool_class: ToolClass) -> None:
        if tool_class is ToolClass.QUARANTINE:
            raise ContractValidationError("promotion needs a trusted class")
        current = self.get(name)
        self._manifests[name] = replace(current, tool_class=tool_class)
        self.log("promote", name, tool_class.value)

    def class_of(self, name: str) -> ToolClass:
        return self.get(name).tool_class

    def breaker_open(self, name: str) -> bool:
        """Un tool con circuit breaker aperto viene escluso dai lease."""
        return self._breakers.is_open(name)

    def breaker_state(self, name: str) -> str:
        """Lo stato del breaker: closed, open o half_open."""
        return self._breakers.breaker(name).state.value

    def reset_breaker(self, name: str) -> None:
        """Azzera il breaker di un tool dopo un intervento esplicito."""
        self._breakers.reset(name)
        self.log("breaker-reset", name)

    def manifests(self) -> tuple[ToolManifest, ...]:
        return tuple(self._manifests.values())

    def record_tool_failure(self, name: str) -> None:
        self._breakers.breaker(name).record_failure()

    def record_tool_success(self, name: str) -> None:
        self._breakers.breaker(name).record_success()

    def available(self) -> tuple[str, ...]:
        """I tool non in quarantena; rete e side effect restano soggetti a lease."""
        return tuple(
            name
            for name, manifest in self._manifests.items()
            if manifest.tool_class is not ToolClass.QUARANTINE
        )

    def requires_consent(self, name: str) -> bool:
        """Effetti esterni sensibili, rete o segreti richiedono consenso esplicito."""
        manifest = self.get(name)
        return manifest.network or manifest.needs_secrets or bool(manifest.side_effects)

    def dry_run(self, name: str, inputs: Mapping[str, object]) -> tuple[str, ...]:
        """I campi di input obbligatori mancanti, senza eseguire nulla."""
        return tuple(field for field in self.get(name).inputs if field not in inputs)

    def lease_for(
        self,
        name: str,
        *,
        lease_id: str,
        subject: str,
        project_id: str,
        work_order_id: str,
        environment: str,
        use_limit: int,
        expires_at: str,
    ) -> CapabilityLease:
        manifest = self.get(name)
        if self.breaker_open(name):
            raise ContractValidationError(
                "a tool with an open circuit breaker cannot be leased: " + name
            )
        if manifest.tool_class is ToolClass.QUARANTINE:
            raise ContractValidationError("a quarantined tool cannot be leased: " + name)
        return CapabilityLease(
            id=lease_id,
            subject=subject,
            project_id=project_id,
            work_order_id=work_order_id,
            action="tool." + name,
            resource=name,
            environment=environment,
            use_limit=use_limit,
            issued_at=utc_now(),
            expires_at=expires_at,
        )

    def log(self, action: str, tool: str, detail: str = "") -> None:
        """Registrazione completa ma priva di segreti: solo metadati."""
        self._audit.append({"at": utc_now(), "action": action, "tool": tool, "detail": detail})

    def audit(self) -> tuple[dict, ...]:
        return tuple(self._audit)
