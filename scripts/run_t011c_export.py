"""Prova reale T-011c: esportazione GGUF/Ollama, valutazione, promozione rifiutata.

Riusa l'adapter reale prodotto da T-011b (`data/model_lab/runs/t011b-smoke-run`)
per esportare `ryzhuk-smoke:0.1` e il base come `ryzhuk-base-qwen05:0.1`, poi
valuta entrambi sui 20 golden RYZHUK e verifica che la promozione senza token
sia rifiutata.
"""

from __future__ import annotations

import json
from pathlib import Path

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.model_lab.contracts import ExperimentRun, TrainingRecipe
from ryzhuk_os.model_lab.service import ModelLabService
from ryzhuk_os.promotion import ApprovalToken, PromotionManager

REPO_ROOT = Path(__file__).resolve().parent.parent
RUN_DIR = REPO_ROOT / "data" / "model_lab" / "runs" / "t011b-smoke-run"
ADAPTER_DIR = RUN_DIR / "adapter"
BASE_MODEL_ID = "Qwen/Qwen2.5-0.5B-Instruct"
CANDIDATE_NAME = "ryzhuk-smoke:0.1"
BASE_OLLAMA_NAME = "ryzhuk-base-qwen05:0.1"


def main() -> int:
    lab = ModelLabService(runs_dir=REPO_ROOT / "data" / "model_lab" / "runs")
    lab.control_plane.create_candidate(
        "qwen2.5-0.5b-instruct", "base-hash-qwen05b", "base"
    )
    lab.register_dataset("ryzhuk-smoke", approved=True)
    recipe_data = json.loads((RUN_DIR / "recipe.json").read_text(encoding="utf-8"))
    recipe = TrainingRecipe.from_dict(recipe_data)
    lab.recipes[recipe.id] = recipe
    lab.experiments["t011b-smoke-run"] = ExperimentRun(
        id="t011b-smoke-run",
        recipe_id=recipe.id,
        idempotency_key="t011b-smoke-idempotency",
        status="completed",
        artifact_id="experiment-t011b-smoke-run",
        metrics={"loss": 1.6373, "adapterPath": str(ADAPTER_DIR)},
    )

    print("=== 1) esportazione candidato (adapter+base -> GGUF -> ollama create) ===")
    export_result = lab.export_to_ollama("t011b-smoke-run", CANDIDATE_NAME)
    print(json.dumps(export_result, indent=2, ensure_ascii=False))

    print("=== 2) esportazione base (per confronto alla pari) ===")
    base_result = lab.export_base_to_ollama(BASE_MODEL_ID, BASE_OLLAMA_NAME)
    print(json.dumps(base_result, indent=2, ensure_ascii=False))

    print("=== 3) valutazione sui 20 golden RYZHUK ===")
    candidate_id = lab.control_plane.registry.slot("candidate").artifact_id
    report = lab.evaluate_candidate(candidate_id, BASE_OLLAMA_NAME, CANDIDATE_NAME)
    print(
        json.dumps(
            {k: v for k, v in report.items() if k != "reportPath"},
            indent=2,
            ensure_ascii=False,
        )
    )
    print("report:", report["reportPath"])

    print("=== 4) promozione senza token: deve essere rifiutata ===")
    bad_token = ApprovalToken(
        id="owner", artifact_hash="wrong", expires_at="9999-01-01T00:00:00Z"
    )
    try:
        PromotionManager(
            lab.control_plane.registry, now="2000-01-01T00:00:00Z"
        ).promote(bad_token, candidate_id)
        print("ERRORE: la promozione senza token valido non è stata rifiutata")
        return 1
    except ContractValidationError as exc:
        print("rifiutata correttamente:", exc)

    print("=== slot finali ===")
    print(json.dumps(lab.control_plane.registry.slots(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
