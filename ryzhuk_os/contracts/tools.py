"""Il contratto del manifest di un tool (§10).

Il Capability Registry sa cosa e' un manifest e quando un tool va in quarantena;
qui c'e' la forma persistita, cosi' il catalogo sopravvive ai riavvii. Le classi
(tool e rischio) viaggiano come stringhe: la mappa verso gli enum vive nel
runtime, non nel contratto.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now

TOOL_CLASSES = ("core-trusted", "office-pack", "project-pack", "quarantine")
RISK_CLASSES = ("low", "medium", "high", "critical")


@dataclass(frozen=True)
class ToolManifestRecord:
    name: str
    version: str
    author: str
    signature: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    required_capabilities: tuple[str, ...] = ()
    network: bool = False
    filesystem: bool = False
    needs_secrets: bool = False
    side_effects: tuple[str, ...] = ()
    reversible: bool = False
    timeout_seconds: int = 30
    rate_limit_per_minute: int = 0
    license: str = ""
    tests: tuple[str, ...] = ()
    risk_class: str = "low"
    data_collected: tuple[str, ...] = ()
    tool_class: str = "quarantine"
    description: str = ""
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "tool-manifest"

    @property
    def id(self) -> str:
        """L'identita' del manifest e' il suo nome: cosi' vive nel repository."""
        return self.name

    def __post_init__(self) -> None:
        require_text("name", self.name)
        require_text("version", self.version)
        require_text("author", self.author)
        require_text("signature", self.signature)
        if not self.inputs or not self.outputs:
            raise ContractValidationError("a tool manifest needs inputs and outputs")
        if self.tool_class not in TOOL_CLASSES:
            raise ContractValidationError("unknown tool class: " + str(self.tool_class))
        if self.risk_class not in RISK_CLASSES:
            raise ContractValidationError("unknown risk class: " + str(self.risk_class))
        if self.timeout_seconds <= 0:
            raise ContractValidationError("timeout_seconds must be positive")
        if self.rate_limit_per_minute < 0:
            raise ContractValidationError("rate_limit_per_minute must be non-negative")
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "version": self.version,
            "author": self.author,
            "signature": self.signature,
            "inputs": list(self.inputs),
            "outputs": list(self.outputs),
            "requiredCapabilities": list(self.required_capabilities),
            "network": self.network,
            "filesystem": self.filesystem,
            "needsSecrets": self.needs_secrets,
            "sideEffects": list(self.side_effects),
            "reversible": self.reversible,
            "timeoutSeconds": self.timeout_seconds,
            "rateLimitPerMinute": self.rate_limit_per_minute,
            "license": self.license,
            "tests": list(self.tests),
            "riskClass": self.risk_class,
            "dataCollected": list(self.data_collected),
            "toolClass": self.tool_class,
            "description": self.description,
            "revision": self.revision,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ToolManifestRecord":
        return cls(
            name=str(data.get("name", "")),
            version=str(data.get("version", "")),
            author=str(data.get("author", "")),
            signature=str(data.get("signature", "")),
            inputs=tuple(data.get("inputs", ())),
            outputs=tuple(data.get("outputs", ())),
            required_capabilities=tuple(data.get("requiredCapabilities", ())),
            network=bool(data.get("network", False)),
            filesystem=bool(data.get("filesystem", False)),
            needs_secrets=bool(data.get("needsSecrets", False)),
            side_effects=tuple(data.get("sideEffects", ())),
            reversible=bool(data.get("reversible", False)),
            timeout_seconds=int(data.get("timeoutSeconds", 30)),
            rate_limit_per_minute=int(data.get("rateLimitPerMinute", 0)),
            license=str(data.get("license", "")),
            tests=tuple(data.get("tests", ())),
            risk_class=str(data.get("riskClass", "low")),
            data_collected=tuple(data.get("dataCollected", ())),
            tool_class=str(data.get("toolClass", "quarantine")),
            description=str(data.get("description", "")),
            revision=int(data.get("revision", 0)),
            created_at=str(data.get("createdAt", utc_now())),
            updated_at=str(data.get("updatedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(ToolManifestRecord.CONTRACT_TYPE, "1.0", ToolManifestRecord)


@dataclass(frozen=True)
class BreakerStateRecord:
    """Lo stato del circuit breaker di un tool (§14), salvato per sopravvivere.

    ``seconds_left`` e' relativo: dice quanto manca alla mezz'apertura, non un
    istante assoluto. Un valore di ``monotonic`` non ha senso dopo un riavvio,
    un tempo che resta si'.
    """

    id: str
    state: str = "closed"
    failures: int = 0
    seconds_left: float = 0.0
    revision: int = 0
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "breaker-state"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        if self.state not in ("closed", "open", "half_open"):
            raise ContractValidationError("unknown breaker state: " + str(self.state))
        if self.failures < 0:
            raise ContractValidationError("failures must be non-negative")
        if self.seconds_left < 0:
            raise ContractValidationError("seconds_left must be non-negative")
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "state": self.state,
            "failures": self.failures,
            "secondsLeft": self.seconds_left,
            "revision": self.revision,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BreakerStateRecord":
        return cls(
            id=str(data.get("id", "")),
            state=str(data.get("state", "closed")),
            failures=int(data.get("failures", 0)),
            seconds_left=float(data.get("secondsLeft", 0.0)),
            revision=int(data.get("revision", 0)),
            updated_at=str(data.get("updatedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(BreakerStateRecord.CONTRACT_TYPE, "1.0", BreakerStateRecord)
