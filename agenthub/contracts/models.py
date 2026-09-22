from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text


class ModelLifecycle(str, Enum):
    STABLE = "stable"
    PREVIEW = "preview"
    DEPRECATED = "deprecated"
    UNKNOWN = "unknown"
    QUARANTINED = "quarantined"


@dataclass(frozen=True)
class ModelDescriptor:
    id: str
    provider: str
    commercial_name: str
    model_id: str
    snapshot: str
    modalities: tuple[str, ...]
    capabilities: tuple[str, ...]
    context_window: int
    pricing: dict
    observed_at: str
    source: str
    lifecycle: ModelLifecycle
    region: str = ""
    data_policy: dict = field(default_factory=dict)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "model-descriptor"

    def __post_init__(self):
        require_text("id", self.id)
        require_text("provider", self.provider)
        require_text("commercial_name", self.commercial_name)
        require_text("model_id", self.model_id)
        require_text("snapshot", self.snapshot)
        require_text("observed_at", self.observed_at)
        require_text("source", self.source)
        if self.context_window < 0:
            raise ContractValidationError("context_window must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "provider": self.provider,
            "commercialName": self.commercial_name,
            "modelId": self.model_id,
            "snapshot": self.snapshot,
            "modalities": list(self.modalities),
            "capabilities": list(self.capabilities),
            "contextWindow": self.context_window,
            "pricing": self.pricing,
            "observedAt": self.observed_at,
            "source": self.source,
            "lifecycle": self.lifecycle.value,
            "region": self.region,
            "dataPolicy": self.data_policy,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ModelDescriptor":
        return cls(
            id=str(data.get("id", "")),
            provider=str(data.get("provider", "")),
            commercial_name=str(data.get("commercialName", "")),
            model_id=str(data.get("modelId", "")),
            snapshot=str(data.get("snapshot", "")),
            modalities=tuple(data.get("modalities", ())),
            capabilities=tuple(data.get("capabilities", ())),
            context_window=int(data.get("contextWindow", 0)),
            pricing=dict(data.get("pricing", {})),
            observed_at=str(data.get("observedAt", "")),
            source=str(data.get("source", "")),
            lifecycle=ModelLifecycle(str(data.get("lifecycle", ""))),
            region=str(data.get("region", "")),
            data_policy=dict(data.get("dataPolicy", {})),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(ModelDescriptor.CONTRACT_TYPE, "1.0", ModelDescriptor)
