import pytest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.model_lab.contracts import TrainingRecipe
from ryzhuk_os.model_lab.service import ModelLabService


def ready_lab():
    lab = ModelLabService()
    lab.control_plane.create_candidate("base", "base-hash", "base")
    lab.register_dataset("ds", approved=True)
    return lab


def test_recipe_preflight_rejects_quantized_training_and_revoked_dataset():
    lab = ready_lab()
    lab.transform("quantize", "base", "q")
    with pytest.raises(ContractValidationError, match="quantized"):
        lab.preflight(TrainingRecipe("r", "sft", "q", "ds"))
    lab.register_dataset("ds", approved=True, revoked=True)
    with pytest.raises(ContractValidationError, match="not approved"):
        lab.preflight(TrainingRecipe("r2", "sft", "base", "ds"))


def test_merge_rejects_wrong_tokenizer_before_producing_output():
    lab = ready_lab()
    with pytest.raises(ContractValidationError, match="tokenizer"):
        lab.transform("convert", "base", "out", tokenizer_id="wrong")
    assert lab.control_plane.registry.artifact("out") is None


def test_remote_resume_idempotency_never_duplicates_experiment_or_artifact():
    lab = ready_lab()
    lab.save_recipe(TrainingRecipe("r", "lora", "base", "ds"))
    first = lab.run("r", "e", "resume-key")
    again = lab.run("r", "different-id", "resume-key")
    assert first == again
    assert len(lab.experiments) == 1


def test_transition_probe_reports_measured_delta_not_self_description():
    report = ready_lab().transition_probe(
        "old", "new", {"tool": 1, "memory": 4}, {"tool": 2}
    )
    assert report["gains"] == {"tool": 1}
    assert report["uncertainty"] == {"memory": 4}
