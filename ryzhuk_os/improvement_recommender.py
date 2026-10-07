"""Il raccomandatore di miglioramento: intervento minimo efficace in ordine.

Prima di modificare i pesi, il sistema valuta in ordine: correzione di
tool/dati/workflow, memoria, prompt, routing, adapter LoRA/QLoRA, SFT/preference,
distillazione/merge/continued pretraining, e full fine-tuning solo se giustificato.
"""

from __future__ import annotations

LADDER = (
    "tool_data_workflow",
    "memory_retrieval",
    "prompt",
    "routing_model",
    "adapter",
    "sft_preferences",
    "distill_merge",
    "full_finetune",
)

WEIGHT_MODIFYING = ("adapter", "sft_preferences", "distill_merge", "full_finetune")


def recommend(problem: str, possible_fixes: tuple[str, ...]) -> str | None:
    """Raccomanda il primo intervento della scala che risolve il problema."""
    for rung in LADDER:
        if rung in possible_fixes:
            return rung
    return None


def requires_justification(rung: str | None) -> bool:
    """Gli interventi che toccano i pesi richiedono una giustificazione."""
    return rung in WEIGHT_MODIFYING


def proposal(
    problem: str,
    rung: str | None,
    *,
    dataset: str,
    cost: str,
    risk: str,
    benchmark: str,
    rollback: str,
    justified: bool,
) -> dict:
    """Una proposta completa: problema, tecnica, dati, costo, rischio, benchmark, rollback."""
    if requires_justification(rung) and not justified:
        raise ValueError(
            "a justification is required for weight-modifying intervention"
        )
    return {
        "problem": problem,
        "technique": rung,
        "dataset": dataset,
        "cost": cost,
        "risk": risk,
        "benchmark": benchmark,
        "rollback": rollback,
    }
