"""Contratti additivi del Model Lab, indipendenti dagli adapter opzionali."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from hashlib import sha256

from ryzhuk_os.contracts.common import (
    ContractValidationError,
    canonical_json,
    require_text,
    utc_now,
)

RECIPE_KINDS = frozenset(
    (
        "sft",
        "lora",
        "qlora",
        "dpo",
        "reward",
        "merge",
        "distill",
        "prune",
        "quantize",
        "convert",
    )
)
EXPERIMENT_STATUSES = frozenset(
    ("planned", "running", "completed", "failed", "cancelled")
)
RECIPE_EXECUTORS = frozenset(("fixture", "local_gpu", "remote_gpu"))

_QWEN3_5_PATTERN = re.compile(r"qwen[\s._-]?3[\s._-]?5", re.IGNORECASE)


def is_qwen3_5_family(*names: str) -> bool:
    """ADR-096 (T-042, requisito 5): la famiglia Qwen3.5, qualunque taglia,
    rifiuta QLoRA (Unsloth sconsiglia la quantizzazione a 4 bit su questi
    modelli); l'addestramento si fa in LoRA bf16. Le altre famiglie non sono
    toccate da questo controllo."""
    return any(_QWEN3_5_PATTERN.search(name or "") for name in names)


@dataclass(frozen=True)
class TrainingRecipe:
    id: str
    kind: str
    base_artifact_id: str
    dataset_id: str = ""
    tokenizer_id: str = ""
    parameters: dict = field(default_factory=dict)
    executor: str = "fixture"
    schema_version: int = 1

    def __post_init__(self) -> None:
        require_text("recipe id", self.id)
        if self.kind not in RECIPE_KINDS:
            raise ContractValidationError("unknown recipe kind: " + self.kind)
        require_text("base artifact", self.base_artifact_id)
        if self.kind in {"sft", "lora", "qlora", "dpo", "reward"}:
            require_text("dataset", self.dataset_id)
        if self.executor not in RECIPE_EXECUTORS:
            raise ContractValidationError("unknown recipe executor: " + self.executor)
        if self.schema_version != 1:
            raise ContractValidationError("unsupported recipe schema")

    def fingerprint(self) -> str:
        return sha256(canonical_json(self.to_dict()).encode()).hexdigest()

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "baseArtifactId": self.base_artifact_id,
            "datasetId": self.dataset_id,
            "tokenizerId": self.tokenizer_id,
            "parameters": self.parameters,
            "executor": self.executor,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "TrainingRecipe":
        return cls(
            id=str(data.get("id", "")),
            kind=str(data.get("kind", "")),
            base_artifact_id=str(data.get("baseArtifactId", "")),
            dataset_id=str(data.get("datasetId", "")),
            tokenizer_id=str(data.get("tokenizerId", "")),
            parameters=dict(data.get("parameters", {})),
            executor=str(data.get("executor", "fixture")),
            schema_version=int(data.get("schemaVersion", 1)),
        )


@dataclass(frozen=True)
class ExperimentRun:
    id: str
    recipe_id: str
    idempotency_key: str
    status: str = "planned"
    seed: int = 0
    artifact_id: str = ""
    metrics: dict = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        for name, value in (
            ("experiment id", self.id),
            ("recipe id", self.recipe_id),
            ("idempotency key", self.idempotency_key),
        ):
            require_text(name, value)
        if self.status not in EXPERIMENT_STATUSES:
            raise ContractValidationError("unknown experiment status: " + self.status)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "recipeId": self.recipe_id,
            "idempotencyKey": self.idempotency_key,
            "status": self.status,
            "seed": self.seed,
            "artifactId": self.artifact_id,
            "metrics": self.metrics,
            "createdAt": self.created_at,
        }
