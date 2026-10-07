"""Prova reale T-011b: addestramento LoRA/QLoRA reale su GPU locale.

Usa `ModelLabService` con `executor=local_gpu` su un dataset di prova approvato
(`data/datasets/ryzhuk_smoke.jsonl`, 24 esempi) e il modello base
`Qwen/Qwen2.5-0.5B-Instruct`, 30 passi. Stampa le righe di avanzamento e il
percorso dell'adapter prodotto.
"""

from __future__ import annotations

import json
from pathlib import Path

from ryzhuk_os.model_lab.contracts import TrainingRecipe
from ryzhuk_os.model_lab.service import ModelLabService

REPO_ROOT = Path(__file__).resolve().parent.parent
DATASET_PATH = REPO_ROOT / "data" / "datasets" / "ryzhuk_smoke.jsonl"


def main() -> int:
    lab = ModelLabService(runs_dir=REPO_ROOT / "data" / "model_lab" / "runs")
    lab.control_plane.create_candidate(
        "qwen2.5-0.5b-instruct", "base-hash-qwen05b", "base"
    )
    lab.register_dataset("ryzhuk-smoke", approved=True)

    recipe = TrainingRecipe(
        id="t011b-smoke",
        kind="lora",
        base_artifact_id="qwen2.5-0.5b-instruct",
        dataset_id="ryzhuk-smoke",
        executor="local_gpu",
        parameters={
            "baseModel": "Qwen/Qwen2.5-0.5B-Instruct",
            "datasetPath": str(DATASET_PATH),
            "steps": 30,
            "checkpointEvery": 10,
            "maxDurationSeconds": 900,
        },
    )
    lab.save_recipe(recipe)
    result = lab.run(recipe.id, "t011b-smoke-run", "t011b-smoke-idempotency")

    print("=== ESPERIMENTO ===")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print("=== AVANZAMENTO (passo, loss, vramPeakGb) ===")
    for entry in result["metrics"].get("progress", []):
        if "step" in entry:
            print(f"step={
                    entry['step']} loss={
                    entry['loss']} vramPeakGb={
                    entry.get('vramPeakGb')}")
        else:
            print(entry)
    print("=== ADAPTER ===")
    print(result["metrics"].get("adapterPath"))
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
