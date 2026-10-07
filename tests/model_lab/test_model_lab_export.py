"""T-011c: ModelLabService.export_to_ollama/evaluate_candidate, con TDD (esportazione e Ollama simulati)."""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.model_lab.contracts import ExperimentRun, TrainingRecipe
from ryzhuk_os.model_lab.service import ModelLabService
from ryzhuk_os.promotion import ApprovalToken, PromotionManager


def ready_lab_with_completed_experiment(adapter_dir: Path) -> ModelLabService:
    lab = ModelLabService()
    lab.control_plane.create_candidate("base", "base-hash", "base")
    lab.register_dataset("ds", approved=True)
    recipe = TrainingRecipe(
        "r1",
        "lora",
        "base",
        "ds",
        parameters={"baseModelId": "Qwen/Qwen2.5-0.5B-Instruct"},
    )
    lab.save_recipe(recipe)
    adapter_dir.mkdir(parents=True, exist_ok=True)
    (adapter_dir / "adapter_config.json").write_text("{}", encoding="utf-8")
    lab.experiments["e1"] = ExperimentRun(
        "e1",
        "r1",
        "key1",
        status="completed",
        artifact_id="experiment-e1",
        metrics={"loss": 1.2, "adapterPath": str(adapter_dir)},
    )
    return lab


class TestExportToOllama(unittest.TestCase):
    def test_export_requires_completed_experiment(self) -> None:
        lab = ModelLabService()
        with self.assertRaises(ContractValidationError):
            lab.export_to_ollama("missing", "ryzhuk-smoke:0.1")

    def test_export_requires_existing_adapter_path(self) -> None:
        lab = ModelLabService()
        lab.control_plane.create_candidate("base", "base-hash", "base")
        lab.register_dataset("ds", approved=True)
        lab.save_recipe(TrainingRecipe("r1", "lora", "base", "ds"))
        lab.experiments["e1"] = ExperimentRun(
            "e1",
            "r1",
            "key1",
            status="completed",
            artifact_id="experiment-e1",
            metrics={},
        )
        with self.assertRaises(ContractValidationError):
            lab.export_to_ollama("e1", "ryzhuk-smoke:0.1")

    def test_export_registers_candidate_with_provenance(self) -> None:
        with TemporaryDirectory() as tmp:
            adapter_dir = Path(tmp) / "adapter"
            lab = ready_lab_with_completed_experiment(adapter_dir)

            def fake_exporter(
                base_model_id,
                output_dir,
                ollama_name,
                *,
                adapter_dir,
                template,
                llama_cpp_dir,
            ):
                return {
                    "ollamaName": ollama_name,
                    "ggufPath": str(Path(output_dir) / "m.gguf"),
                    "ggufHash": "a" * 64,
                }

            result = lab.export_to_ollama(
                "e1", "ryzhuk-smoke:0.1", exporter=fake_exporter
            )
            self.assertEqual(result["ollamaName"], "ryzhuk-smoke:0.1")
            artifact = lab.control_plane.registry.artifact("ollama-ryzhuk-smoke:0.1")
            self.assertIsNotNone(artifact)
            self.assertEqual(artifact.kind, "gguf")
            self.assertIn("base", artifact.provenance)
            self.assertIn("r1", artifact.provenance)
            self.assertIn("ds", artifact.provenance)
            self.assertEqual(
                lab.control_plane.registry.slot("candidate").artifact_id, artifact.id
            )


class TestEvaluateCandidate(unittest.TestCase):
    def test_evaluate_candidate_stores_report_and_returns_status(self) -> None:
        lab = ModelLabService()

        def fake_comparator(golden_path, base_model, candidate_model):
            return {
                "baseModel": {"model": base_model, "average": 0.2},
                "candidateModel": {"model": candidate_model, "average": 0.6},
                "status": "promotable",
                "reason": "",
                "reportPath": "data/eval/reports/fake.json",
            }

        report = lab.evaluate_candidate(
            "cand", "ryzhuk-base:0.1", "ryzhuk-smoke:0.1", comparator=fake_comparator
        )
        self.assertEqual(report["status"], "promotable")
        self.assertIn("cand", lab.evaluations)
        self.assertIn(report, lab.state()["evaluations"])


class TestPromotionRequiresOwnerToken(unittest.TestCase):
    def test_promotion_without_valid_token_is_rejected(self) -> None:
        with TemporaryDirectory() as tmp:
            adapter_dir = Path(tmp) / "adapter"
            lab = ready_lab_with_completed_experiment(adapter_dir)

            def fake_exporter(
                base_model_id,
                output_dir,
                ollama_name,
                *,
                adapter_dir,
                template,
                llama_cpp_dir,
            ):
                return {
                    "ollamaName": ollama_name,
                    "ggufPath": "x.gguf",
                    "ggufHash": "b" * 64,
                }

            lab.export_to_ollama("e1", "ryzhuk-smoke:0.1", exporter=fake_exporter)
            candidate_id = lab.control_plane.registry.slot("candidate").artifact_id
            bad_token = ApprovalToken(
                id="owner",
                artifact_hash="wrong-hash",
                expires_at="9999-01-01T00:00:00Z",
            )
            with self.assertRaises(ContractValidationError):
                PromotionManager(
                    lab.control_plane.registry, now="2000-01-01T00:00:00Z"
                ).promote(bad_token, candidate_id)
            # rimane Candidate: nessuna promozione a Stable senza token valido
            self.assertEqual(lab.control_plane.registry.slot("stable").artifact_id, "")


if __name__ == "__main__":
    unittest.main()
