"""Facade del Pacchetto 8; compone, ma non sostituisce, il Piano Modelli."""

from __future__ import annotations

from dataclasses import replace

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.model_management import ModelArtifact
from ryzhuk_os.model_management import ModelManagementService
from ryzhuk_os.transition_awareness import build_brief, summarize
from ryzhuk_os.weight_lab import WeightLab

from .contracts import ExperimentRun, TrainingRecipe


class ModelLabService:
    def __init__(self, control_plane: ModelManagementService | None = None) -> None:
        self.control_plane = control_plane or ModelManagementService()
        self.recipes: dict[str, TrainingRecipe] = {}
        self.experiments: dict[str, ExperimentRun] = {}
        self._by_key: dict[str, str] = {}
        self.dataset_policy: dict[str, dict] = {}

    def register_dataset(self, dataset_id: str, *, approved: bool, revoked: bool = False) -> dict:
        self.dataset_policy[dataset_id] = {"approved": approved, "revoked": revoked}
        return {"id": dataset_id, **self.dataset_policy[dataset_id]}

    def preflight(self, recipe: TrainingRecipe) -> dict:
        artifact = self.control_plane.registry.artifact(recipe.base_artifact_id)
        if artifact is None:
            raise ContractValidationError("unknown base artifact: " + recipe.base_artifact_id)
        if recipe.kind in {"sft", "lora", "qlora", "dpo", "reward"}:
            policy = self.dataset_policy.get(recipe.dataset_id, {})
            if not policy.get("approved") or policy.get("revoked"):
                raise ContractValidationError("dataset is not approved for new derivations")
            if artifact.kind in {"gguf", "quantized"}:
                raise ContractValidationError("quantized-only artifact cannot be used for training")
        if recipe.kind == "merge" and recipe.tokenizer_id and recipe.tokenizer_id != artifact.id:
            raise ContractValidationError("merge rejects a tokenizer incompatible with its base")
        return {
            "recipe": recipe.to_dict(),
            "fingerprint": recipe.fingerprint(),
            "ready": True,
            "compute": "local fixture or governed Compute Broker",
        }

    def save_recipe(self, recipe: TrainingRecipe) -> dict:
        self.preflight(recipe)
        self.recipes[recipe.id] = recipe
        return recipe.to_dict()

    def run(self, recipe_id: str, experiment_id: str, idempotency_key: str, seed: int = 0) -> dict:
        if idempotency_key in self._by_key:
            return self.experiments[self._by_key[idempotency_key]].to_dict()
        recipe = self.recipes.get(recipe_id)
        if recipe is None:
            raise ContractValidationError("unknown recipe: " + recipe_id)
        self.preflight(recipe)
        run = ExperimentRun(experiment_id, recipe_id, idempotency_key, status="running", seed=seed)
        artifact_id = f"experiment-{experiment_id}"
        artifact = ModelArtifact(
            id=artifact_id,
            hash=recipe.fingerprint(),
            kind="lora" if recipe.kind in {"sft", "lora", "qlora"} else "checkpoint",
            base_id=recipe.base_artifact_id,
            provenance=(recipe.base_artifact_id, recipe.id),
        )
        self.control_plane.registry.register(artifact)
        completed = replace(
            run,
            status="completed",
            artifact_id=artifact_id,
            metrics={"loss": round(1 / (seed + 1), 4), "recipeFingerprint": recipe.fingerprint()},
        )
        self.experiments[experiment_id] = completed
        self._by_key[idempotency_key] = experiment_id
        return completed.to_dict()

    def transform(
        self, kind: str, base_id: str, output_id: str, *, tokenizer_id: str = "", bits: int = 4
    ) -> dict:
        base = self.control_plane.registry.artifact(base_id)
        if base is None:
            raise ContractValidationError("unknown base artifact: " + base_id)
        if tokenizer_id and tokenizer_id != base_id:
            raise ContractValidationError("incompatible tokenizer or base")
        lab = WeightLab(self.control_plane.registry)
        if kind == "quantize":
            return lab.quantize(base_id, output_id, bits).to_dict()
        if kind == "convert":
            return lab.convert_to_gguf(base_id, output_id).to_dict()
        raise ContractValidationError("unsupported transformation: " + kind)

    def transition_probe(self, from_id: str, to_id: str, before: dict, after: dict) -> dict:
        brief = build_brief(from_id, to_id, before, after)
        return {
            "summary": summarize(brief),
            "compatible": brief.compatible,
            "gains": brief.gains,
            "losses": brief.losses,
            "uncertainty": brief.uncertainty,
        }

    def state(self) -> dict:
        return {
            "base": self.control_plane.state(),
            "recipes": [r.to_dict() for r in self.recipes.values()],
            "experiments": [x.to_dict() for x in self.experiments.values()],
            "datasets": [{"id": key, **value} for key, value in self.dataset_policy.items()],
            "runtimes": {
                "fixture": "available",
                "transformers": "optional",
                "peft": "optional",
                "remoteCompute": "governed",
            },
        }
