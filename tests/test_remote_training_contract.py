from ryzhuk_os.model_lab.contracts import RECIPE_EXECUTORS, TrainingRecipe


def test_remote_gpu_is_a_supported_governed_executor():
    assert "remote_gpu" in RECIPE_EXECUTORS
    recipe = TrainingRecipe(
        id="remote-1",
        kind="lora",
        base_artifact_id="base",
        dataset_id="dataset",
        executor="remote_gpu",
    )
    assert recipe.executor == "remote_gpu"
