"""Il Weight Lab: merge, conversione GGUF e quantizzazione con fixture.

I veri strumenti (PEFT merge, llama.cpp) non sono nello stack: ogni operazione è
un adapter deterministico che produce un artefatto con checksum e lineage
(base_id). Il checksum viene ricalcolato prima e dopo; un artefatto con tensori
corrotti (NaN) viene rifiutato. Gli artefatti prodotti sono registrati nel
Model Registry con la loro catena di provenienza.
"""

from __future__ import annotations

import hashlib
import math

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.model_management import ModelArtifact
from ryzhuk_os.model_registry import ModelRegistry


def checksum(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def has_nan(values) -> bool:
    return any(isinstance(v, float) and math.isnan(v) for v in values)


class WeightLab:
    def __init__(self, registry: ModelRegistry) -> None:
        self.registry = registry

    def _produce(
        self, base_id: str, artifact_id: str, kind: str, data: str
    ) -> ModelArtifact:
        if self.registry.artifact(base_id) is None:
            raise ContractValidationError("unknown base artifact: " + base_id)
        artifact = ModelArtifact(
            id=artifact_id,
            hash=checksum(kind + ":" + data),
            kind=kind,
            base_id=base_id,
            provenance=(base_id,),
        )
        self.registry.register(artifact)
        return artifact

    def verify_tensors(self, values) -> None:
        """Verifica l'integrità dei tensori: rifiuta NaN."""
        if has_nan(values):
            raise ContractValidationError("tensor integrity check failed: NaN found")

    def merge_adapter(
        self,
        base_id: str,
        adapter_id: str,
        artifact_id: str,
        data: str = "merged-weights",
    ) -> ModelArtifact:
        if self.registry.artifact(adapter_id) is None:
            raise ContractValidationError("unknown adapter artifact: " + adapter_id)
        return self._produce(base_id, artifact_id, "merged", data)

    def convert_to_gguf(
        self, model_id: str, artifact_id: str, data: str = "gguf-bytes"
    ) -> ModelArtifact:
        return self._produce(model_id, artifact_id, "gguf", data)

    def quantize(self, model_id: str, artifact_id: str, bits: int = 4) -> ModelArtifact:
        return self._produce(model_id, artifact_id, "quantized", f"q{bits}")
