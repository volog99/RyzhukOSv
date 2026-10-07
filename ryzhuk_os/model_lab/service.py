"""Facade del Pacchetto 8; compone, ma non sostituisce, il Piano Modelli."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from ryzhuk_os import real_training
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.compute import LeaseState
from ryzhuk_os.contracts.model_management import ModelArtifact
from ryzhuk_os.model_management import ModelManagementService
from ryzhuk_os.model_pipeline_bridge import GovernedModelPipeline
from ryzhuk_os.transition_awareness import build_brief, summarize
from ryzhuk_os.weight_lab import WeightLab

from . import eval_golden, ollama_export
from .contracts import ExperimentRun, TrainingRecipe, is_qwen3_5_family
from .local_executor import LocalGpuExecutor

DEFAULT_RUNS_DIR = Path("data") / "model_lab" / "runs"
DEFAULT_MAX_DURATION_SECONDS = 3600.0
DEFAULT_GOLDEN_PATH = Path("data") / "eval" / "ryzhuk_golden.jsonl"


class ModelLabService:
    def __init__(
        self,
        control_plane: ModelManagementService | None = None,
        *,
        control_service: object | None = None,
        local_executor: LocalGpuExecutor | None = None,
        runs_dir: Path = DEFAULT_RUNS_DIR,
        max_duration_seconds: float = DEFAULT_MAX_DURATION_SECONDS,
    ) -> None:
        self.control_plane = control_plane or ModelManagementService()
        self.recipes: dict[str, TrainingRecipe] = {}
        self.experiments: dict[str, ExperimentRun] = {}
        self._by_key: dict[str, str] = {}
        self.dataset_policy: dict[str, dict] = {}
        self.control_service = control_service
        self.local_executor = local_executor
        self.runs_dir = Path(runs_dir)
        self.max_duration_seconds = max_duration_seconds
        self.evaluations: dict[str, dict] = {}
        self.governed_pipeline = GovernedModelPipeline(self.control_plane.registry)

    def register_dataset(
        self, dataset_id: str, *, approved: bool, revoked: bool = False
    ) -> dict:
        self.dataset_policy[dataset_id] = {"approved": approved, "revoked": revoked}
        return {"id": dataset_id, **self.dataset_policy[dataset_id]}

    def preflight(self, recipe: TrainingRecipe) -> dict:
        artifact = self.control_plane.registry.artifact(recipe.base_artifact_id)
        if artifact is None:
            raise ContractValidationError(
                "unknown base artifact: " + recipe.base_artifact_id
            )
        if recipe.kind == "qlora" and is_qwen3_5_family(
            artifact.id,
            recipe.base_artifact_id,
            str(recipe.parameters.get("baseModel", "")),
        ):
            raise ContractValidationError(
                "ADR-096: la famiglia Qwen3.5 rifiuta QLoRA (differenze di "
                "quantizzazione troppo alte); usa 'lora' (bf16)"
            )
        if recipe.kind in {"sft", "lora", "qlora", "dpo", "reward"}:
            policy = self.dataset_policy.get(recipe.dataset_id, {})
            if not policy.get("approved") or policy.get("revoked"):
                raise ContractValidationError(
                    "dataset is not approved for new derivations"
                )
            if artifact.kind in {"gguf", "quantized"}:
                raise ContractValidationError(
                    "quantized-only artifact cannot be used for training"
                )
        if (
            recipe.kind == "merge"
            and recipe.tokenizer_id
            and recipe.tokenizer_id != artifact.id
        ):
            raise ContractValidationError(
                "merge rejects a tokenizer incompatible with its base"
            )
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

    def run(
        self, recipe_id: str, experiment_id: str, idempotency_key: str, seed: int = 0
    ) -> dict:
        if idempotency_key in self._by_key:
            return self.experiments[self._by_key[idempotency_key]].to_dict()
        recipe = self.recipes.get(recipe_id)
        if recipe is None:
            raise ContractValidationError("unknown recipe: " + recipe_id)
        self.preflight(recipe)
        if recipe.executor == "local_gpu":
            return self._run_local_gpu(recipe, experiment_id, idempotency_key, seed)
        return self._run_fixture(recipe, experiment_id, idempotency_key, seed)

    def _run_fixture(
        self,
        recipe: TrainingRecipe,
        experiment_id: str,
        idempotency_key: str,
        seed: int,
    ) -> dict:
        run = ExperimentRun(
            experiment_id, recipe.id, idempotency_key, status="running", seed=seed
        )
        artifact_id = f"experiment-{experiment_id}"
        artifact = ModelArtifact(
            id=artifact_id,
            hash=recipe.fingerprint(),
            kind="lora" if recipe.kind in {"sft", "lora", "qlora"} else "checkpoint",
            base_id=recipe.base_artifact_id,
            provenance=(recipe.base_artifact_id, recipe.id),
        )
        self.governed_pipeline.candidate(artifact)
        completed = replace(
            run,
            status="completed",
            artifact_id=artifact_id,
            metrics={
                "loss": round(1 / (seed + 1), 4),
                "recipeFingerprint": recipe.fingerprint(),
            },
        )
        self.experiments[experiment_id] = completed
        self._by_key[idempotency_key] = experiment_id
        return completed.to_dict()

    def _run_local_gpu(
        self,
        recipe: TrainingRecipe,
        experiment_id: str,
        idempotency_key: str,
        seed: int,
    ) -> dict:
        if not (real_training.real_available() and real_training.cuda_available()):
            raise ContractValidationError(
                "local_gpu executor requires torch+peft and a CUDA device; stack not available"
            )
        resume_from = str(recipe.parameters.get("resumeFrom") or "")
        output_dir = self.runs_dir / (resume_from or experiment_id)
        output_dir.mkdir(parents=True, exist_ok=True)
        recipe_path = output_dir / "recipe.json"
        recipe_path.write_text(json.dumps(recipe.to_dict()), encoding="utf-8")

        lease_id = f"model-lab-{experiment_id}"
        ensure_lease = getattr(self.control_service, "ensure_lease", None)
        if callable(ensure_lease):
            ensure_lease(
                lease_id,
                hourly_usd=Decimal("0"),
                budget_usd=Decimal("0"),
                provider="local_gpu",
                owner_id="operatore",
                state=LeaseState.RUNNING,
            )

        run = ExperimentRun(
            experiment_id, recipe.id, idempotency_key, status="running", seed=seed
        )
        # visibile a GET /api/model-lab/state durante il run
        self.experiments[experiment_id] = run

        def _on_progress(entry: dict) -> None:
            live = self.experiments.get(experiment_id)
            if live is None or live.status != "running":
                return
            progress = list(live.metrics.get("progress", [])) + [entry]
            self.experiments[experiment_id] = replace(
                live, metrics={**live.metrics, "progress": progress}
            )

        executor = self.local_executor or LocalGpuExecutor(
            control_service=self.control_service
        )
        result = executor.run(
            recipe_path=recipe_path,
            output_dir=output_dir,
            lease_id=lease_id,
            max_duration_seconds=float(
                recipe.parameters.get("maxDurationSeconds", self.max_duration_seconds)
            ),
            on_progress=_on_progress,
        )

        artifact_id = f"experiment-{experiment_id}"
        status = result["status"]
        if status == "completed":
            adapter_path = Path(
                str(result.get("adapter_path") or output_dir / "adapter")
            )
            artifact_hash = (
                _hash_tree(adapter_path)
                if adapter_path.exists()
                else recipe.fingerprint()
            )
            artifact = ModelArtifact(
                id=artifact_id,
                hash=artifact_hash,
                kind=(
                    "lora" if recipe.kind in {"sft", "lora", "qlora"} else "checkpoint"
                ),
                base_id=recipe.base_artifact_id,
                path=str(adapter_path),
                provenance=(
                    recipe.base_artifact_id,
                    recipe.id,
                    recipe.dataset_id,
                    artifact_hash,
                ),
            )
            self.governed_pipeline.candidate(artifact)
        else:
            artifact_id = ""
        completed = replace(
            run,
            status=status,
            artifact_id=artifact_id,
            metrics={
                "loss": result.get("final_loss"),
                "recipeFingerprint": recipe.fingerprint(),
                "progress": result.get("progress", []),
                "adapterPath": result.get("adapter_path", ""),
                "vramPeakGb": result.get("vram_peak_gb"),
                "checkpointValid": result.get("checkpoint_valid", False),
                "reason": result.get("reason", ""),
            },
        )
        self.experiments[experiment_id] = completed
        self._by_key[idempotency_key] = experiment_id
        return completed.to_dict()

    def transform(
        self,
        kind: str,
        base_id: str,
        output_id: str,
        *,
        tokenizer_id: str = "",
        bits: int = 4,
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

    def export_to_ollama(
        self,
        experiment_id: str,
        ollama_name: str,
        *,
        base_model_id: str = "",
        template: str = "",
        llama_cpp_dir: Path = ollama_export.DEFAULT_LLAMA_CPP_DIR,
        exporter: Callable[..., dict] = ollama_export.export_model,
    ) -> dict:
        """Esporta l'adapter di un esperimento completato come modello Ollama reale.

        Fusione adapter+base -> GGUF -> `ollama create` (via `ollama_export`);
        l'artefatto GGUF risultante entra nel registro come Candidate, con
        provenienza (base, ricetta, dataset, hash GGUF).
        """
        experiment = self.experiments.get(experiment_id)
        if experiment is None or experiment.status != "completed":
            raise ContractValidationError("experiment not completed: " + experiment_id)
        adapter_path = str(experiment.metrics.get("adapterPath") or "")
        if not adapter_path or not Path(adapter_path).exists():
            raise ContractValidationError(
                "adapter not found for experiment: " + experiment_id
            )
        recipe = self.recipes.get(experiment.recipe_id)
        recipe_params = recipe.parameters if recipe else {}
        resolved_base = (
            base_model_id
            or str(recipe_params.get("baseModelId") or "")
            or str(recipe_params.get("baseModel") or "")
        )
        if not resolved_base:
            raise ContractValidationError(
                "baseModelId missing: pass it or set it in the recipe"
            )
        output_dir = self.runs_dir / experiment_id / "export"
        result = exporter(
            resolved_base,
            output_dir,
            ollama_name,
            adapter_dir=Path(adapter_path),
            template=template,
            llama_cpp_dir=llama_cpp_dir,
        )
        gguf_hash = result["ggufHash"]
        artifact_id = f"ollama-{ollama_name}"
        artifact = ModelArtifact(
            id=artifact_id,
            hash=gguf_hash,
            kind="gguf",
            base_id=recipe.base_artifact_id if recipe else resolved_base,
            path=ollama_name,
            provenance=(
                recipe.base_artifact_id if recipe else resolved_base,
                recipe.id if recipe else "",
                recipe.dataset_id if recipe else "",
                gguf_hash,
            ),
        )
        self.control_plane.registry.register(artifact)
        self.control_plane.registry.set_slot("candidate", artifact_id)
        return {"artifact": artifact.to_dict(), **result}

    def export_base_to_ollama(
        self,
        base_model_id: str,
        ollama_name: str,
        *,
        template: str = "",
        llama_cpp_dir: Path = ollama_export.DEFAULT_LLAMA_CPP_DIR,
        exporter: Callable[..., dict] = ollama_export.export_model,
    ) -> dict:
        """Esporta il solo modello base come modello Ollama, per il confronto alla pari."""
        output_dir = self.runs_dir / "base-export" / ollama_name.replace(":", "_")
        return exporter(
            base_model_id,
            output_dir,
            ollama_name,
            adapter_dir=None,
            template=template,
            llama_cpp_dir=llama_cpp_dir,
        )

    def evaluate_candidate(
        self,
        candidate_id: str,
        base_model: str,
        candidate_model: str,
        *,
        golden_path: Path = DEFAULT_GOLDEN_PATH,
        comparator: Callable[..., dict] = eval_golden.run_comparison,
    ) -> dict:
        """Valuta base e candidato sui 20 golden; soglia: la media del candidato deve superare quella del base."""
        report = comparator(golden_path, base_model, candidate_model)
        self.evaluations[candidate_id] = report
        return report

    def evaluate_and_prepare_release(
        self,
        candidate_id: str,
        base_model: str,
        candidate_model: str,
        *,
        golden_path: Path = DEFAULT_GOLDEN_PATH,
        comparator: Callable[..., dict] = eval_golden.run_comparison,
    ) -> dict:
        """Run the golden evaluation and return release evidence, without promoting."""
        report = self.evaluate_candidate(
            candidate_id,
            base_model,
            candidate_model,
            golden_path=golden_path,
            comparator=comparator,
        )
        passed = bool(report.get("passed", report.get("candidateWins", False)))
        evidence = f"golden:{candidate_id}:{
            sha256(
                json.dumps(
                    report,
                    sort_keys=True).encode()).hexdigest()}"
        return {
            "candidateId": candidate_id,
            "passed": passed,
            "evidence": [evidence],
            "report": report,
        }

    def transition_probe(
        self, from_id: str, to_id: str, before: dict, after: dict
    ) -> dict:
        brief = build_brief(from_id, to_id, before, after)
        return {
            "summary": summarize(brief),
            "compatible": brief.compatible,
            "gains": brief.gains,
            "losses": brief.losses,
            "uncertainty": brief.uncertainty,
        }

    def plan_compute(
        self, recipe_id: str, *, local_vram_gb: float, local_ram_gb: float, lease=None
    ) -> dict:
        recipe = self.recipes.get(recipe_id)
        if recipe is None:
            raise ContractValidationError("unknown recipe: " + recipe_id)
        params = recipe.parameters
        plan = self.governed_pipeline.plan_compute(
            required_vram_gb=float(params.get("vramGb", 0)),
            required_ram_gb=float(params.get("ramGb", 0)),
            local_vram_gb=local_vram_gb,
            local_ram_gb=local_ram_gb,
            lease=lease,
        )
        return plan.to_dict()

    def release_candidate(
        self,
        artifact_id: str,
        *,
        review_approved: bool,
        evidence: tuple[str, ...] = (),
        owner_approved: bool = False,
    ) -> dict:
        return self.governed_pipeline.promote(
            artifact_id,
            review_approved=review_approved,
            evidence=evidence,
            owner_approved=owner_approved,
        )

    def state(self) -> dict:
        return {
            "base": self.control_plane.state(),
            "recipes": [r.to_dict() for r in self.recipes.values()],
            "experiments": [x.to_dict() for x in self.experiments.values()],
            "datasets": [
                {"id": key, **value} for key, value in self.dataset_policy.items()
            ],
            "evaluations": list(self.evaluations.values()),
            "runtimes": {
                "fixture": "available",
                "transformers": "optional",
                "peft": "optional",
                "remoteCompute": "governed",
            },
        }


def _hash_tree(path: Path) -> str:
    """Deterministic SHA-256 of a file or adapter directory."""
    digest = sha256()
    files = (
        [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
    )
    for item in files:
        relative = item.name if path.is_file() else str(item.relative_to(path))
        digest.update(relative.encode("utf-8"))
        digest.update(item.read_bytes())
    return digest.hexdigest()
