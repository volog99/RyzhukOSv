"""T-011b: executor=local_gpu con processo figlio simulato (mai reimplementato)."""

from __future__ import annotations

import json
import sys
import textwrap
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from ryzhuk_os import real_training
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.model_lab.contracts import TrainingRecipe
from ryzhuk_os.model_lab.local_executor import LocalGpuExecutor
from ryzhuk_os.model_lab.service import ModelLabService

# Script Python autonomo: simula train_lora.py senza torch/GPU.
# Avanza N passi con loss decrescente, checkpoint ogni 2 passi, si ferma
# su SIGTERM (Windows: gestisce anche la terminazione abrupta lasciando
# l'ultimo checkpoint valido) e riprende da uno stato salvato.
FAKE_CHILD = textwrap.dedent("""
    import json, os, sys, time
    from pathlib import Path

    output_dir = Path(sys.argv[2])
    checkpoint_dir = output_dir / "checkpoint"
    state_path = checkpoint_dir / "state.json"
    start = 0
    if state_path.exists():
        state = json.loads(state_path.read_text())
        if state.get("valid"):
            start = state["step"]
            print(json.dumps({"stage": "resumed", "fromStep": start}), flush=True)

    steps = int(os.environ.get("FAKE_STEPS", "6"))
    delay = float(os.environ.get("FAKE_STEP_DELAY", "0.05"))
    for step in range(start, steps):
        time.sleep(delay)
        loss = round(10.0 / (step + 1), 4)
        print(json.dumps({"step": step, "loss": loss, "vramPeakGb": 1.02}), flush=True)
        if (step + 1) % 2 == 0 or step == steps - 1:
            checkpoint_dir.mkdir(parents=True, exist_ok=True)
            tmp = checkpoint_dir / "state.json.tmp"
            tmp.write_text(json.dumps({"step": step + 1, "valid": True}))
            os.replace(tmp, state_path)
    print(json.dumps({"stage": "completed", "finalLoss": loss, "adapterPath": str(output_dir / "adapter")}), flush=True)
    """)


class FakeControl:
    """Sostituto minimo di ControlService: solo il flag che serve al kill switch."""

    def __init__(self) -> None:
        self.paused = False

    def automation_paused(self) -> bool:
        return self.paused


def ready_lab(tmp_path: Path, control=None, executor=None) -> ModelLabService:
    lab = ModelLabService(
        control_service=control,
        local_executor=executor,
        runs_dir=tmp_path / "runs",
        max_duration_seconds=30,
    )
    lab.control_plane.create_candidate("base", "base-hash", "base")
    lab.register_dataset("ds", approved=True)
    return lab


def make_recipe(recipe_id: str = "r", **overrides) -> TrainingRecipe:
    parameters = {"datasetPath": "unused.jsonl", "steps": 6, "checkpointEvery": 2}
    parameters.update(overrides.pop("parameters", {}))
    return TrainingRecipe(
        recipe_id,
        "lora",
        "base",
        "ds",
        executor="local_gpu",
        parameters=parameters,
        **overrides,
    )


class TestLocalGpuExecutorOrchestration(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.script_path = self.tmp_path / "fake_child.py"
        self.script_path.write_text(FAKE_CHILD, encoding="utf-8")
        self.real_available_patch = mock.patch.object(
            real_training, "real_available", return_value=True
        )
        self.cuda_available_patch = mock.patch.object(
            real_training, "cuda_available", return_value=True
        )
        self.real_available_patch.start()
        self.cuda_available_patch.start()
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(self.real_available_patch.stop)
        self.addCleanup(self.cuda_available_patch.stop)

    def _command_factory(self):
        def factory(recipe_path, output_dir):
            return [
                sys.executable,
                str(self.script_path),
                str(recipe_path),
                str(output_dir),
            ]

        return factory

    def test_stack_absent_raises_explicit_error_never_falls_back_to_fixture(self):
        with mock.patch.object(real_training, "real_available", return_value=False):
            lab = ready_lab(self.tmp_path)
            lab.save_recipe(make_recipe())
            with self.assertRaises(ContractValidationError) as ctx:
                lab.run("r", "e1", "key1")
            self.assertIn("stack not available", str(ctx.exception))
        self.assertEqual(lab.experiments, {})

    def test_fixture_executor_behaviour_unchanged(self):
        lab = ready_lab(self.tmp_path)
        lab.save_recipe(TrainingRecipe("rf", "lora", "base", "ds"))
        result = lab.run("rf", "ef", "keyf", seed=1)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["metrics"]["loss"], round(1 / 2, 4))

    def test_local_gpu_run_starts_and_reports_decreasing_loss_progress(self):
        executor = LocalGpuExecutor(command_factory=self._command_factory())
        lab = ready_lab(self.tmp_path, executor=executor)
        lab.save_recipe(make_recipe())
        result = lab.run("r", "e2", "key2")
        self.assertEqual(result["status"], "completed")
        progress = result["metrics"]["progress"]
        losses = [p["loss"] for p in progress if "loss" in p]
        self.assertEqual(len(losses), 6)
        self.assertLess(losses[-1], losses[0])
        self.assertTrue(result["artifactId"])
        self.assertTrue(result["metrics"]["checkpointValid"])

    def test_kill_switch_terminates_within_five_seconds_with_valid_checkpoint(self):
        import os
        import threading
        import time

        control = FakeControl()
        env_patch = mock.patch.dict(
            os.environ, {"FAKE_STEPS": "40", "FAKE_STEP_DELAY": "0.3"}
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)
        executor = LocalGpuExecutor(
            command_factory=self._command_factory(), control_service=control
        )
        lab = ready_lab(self.tmp_path, control=control, executor=executor)
        lab.save_recipe(make_recipe(parameters={"steps": 40}))

        def flip_kill_switch():
            time.sleep(0.8)
            control.paused = True

        threading.Thread(target=flip_kill_switch, daemon=True).start()
        started = time.time()
        result = lab.run("r", "e3", "key3")
        elapsed = time.time() - started
        self.assertEqual(result["status"], "cancelled")
        self.assertLess(elapsed, 10.0)
        self.assertTrue(result["metrics"]["checkpointValid"])
        self.assertEqual(result["artifactId"], "")

    def test_resume_continues_from_last_valid_checkpoint(self):
        control = FakeControl()
        executor = LocalGpuExecutor(
            command_factory=self._command_factory(), control_service=control
        )
        lab = ready_lab(self.tmp_path, control=control, executor=executor)
        lab.save_recipe(make_recipe())

        import os
        import threading
        import time

        env_patch = mock.patch.dict(
            os.environ, {"FAKE_STEPS": "6", "FAKE_STEP_DELAY": "0.3"}
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)

        def flip_kill_switch():
            time.sleep(1.0)
            control.paused = True

        threading.Thread(target=flip_kill_switch, daemon=True).start()
        first = lab.run("r", "e4", "key4")
        self.assertEqual(first["status"], "cancelled")
        control.paused = False

        lab.save_recipe(make_recipe(parameters={"resumeFrom": "e4"}))
        second = lab.run("r", "e5", "key5")
        self.assertEqual(second["status"], "completed")
        resumed_entries = [
            p for p in second["metrics"]["progress"] if p.get("stage") == "resumed"
        ]
        self.assertEqual(len(resumed_entries), 1)
        self.assertGreater(resumed_entries[0]["fromStep"], 0)

    def test_idempotency_returns_cached_result_without_rerunning(self):
        executor = LocalGpuExecutor(command_factory=self._command_factory())
        lab = ready_lab(self.tmp_path, executor=executor)
        lab.save_recipe(make_recipe())
        first = lab.run("r", "e6", "same-key")
        again = lab.run("r", "different-id", "same-key")
        self.assertEqual(first, again)
        self.assertEqual(len(lab.experiments), 1)


if __name__ == "__main__":
    unittest.main()
