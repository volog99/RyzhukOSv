"""T-011c: esportazione GGUF/Ollama con conversione e `ollama create` simulati."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.model_lab import ollama_export


class FakeCompletedProcess:
    def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class TestConvertToGguf(unittest.TestCase):
    def test_missing_llama_cpp_script_raises_explicit_error(self) -> None:
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ContractValidationError) as ctx:
                ollama_export.convert_to_gguf(
                    Path(tmp) / "merged",
                    Path(tmp) / "out.gguf",
                    llama_cpp_dir=Path(tmp) / "no-llama-cpp",
                )
            self.assertIn("llama.cpp non clonato", str(ctx.exception))

    def test_successful_conversion_calls_script_and_returns_path(self) -> None:
        with TemporaryDirectory() as tmp:
            llama_cpp_dir = Path(tmp) / "llama.cpp"
            llama_cpp_dir.mkdir()
            script = llama_cpp_dir / "convert_hf_to_gguf.py"
            script.write_text("# fake", encoding="utf-8")
            gguf_path = Path(tmp) / "out.gguf"

            def fake_run(cmd, **kwargs):
                Path(gguf_path).write_bytes(b"fake-gguf-bytes")
                self.assertIn(str(script), cmd)
                self.assertIn("--outtype", cmd)
                return FakeCompletedProcess(0)

            result = ollama_export.convert_to_gguf(
                Path(tmp) / "merged",
                gguf_path,
                llama_cpp_dir=llama_cpp_dir,
                run=fake_run,
            )
            self.assertEqual(result, gguf_path)
            self.assertTrue(gguf_path.exists())

    def test_nonzero_exit_raises_with_stderr_detail(self) -> None:
        with TemporaryDirectory() as tmp:
            llama_cpp_dir = Path(tmp) / "llama.cpp"
            llama_cpp_dir.mkdir()
            (llama_cpp_dir / "convert_hf_to_gguf.py").write_text(
                "# fake", encoding="utf-8"
            )

            def fake_run(cmd, **kwargs):
                return FakeCompletedProcess(1, stderr="unsupported architecture")

            with self.assertRaises(ContractValidationError) as ctx:
                ollama_export.convert_to_gguf(
                    Path(tmp) / "merged",
                    Path(tmp) / "out.gguf",
                    llama_cpp_dir=llama_cpp_dir,
                    run=fake_run,
                )
            self.assertIn("unsupported architecture", str(ctx.exception))


class TestOllamaCreate(unittest.TestCase):
    def test_ollama_create_failure_raises_explicit_error(self) -> None:
        with TemporaryDirectory() as tmp:
            modelfile = Path(tmp) / "Modelfile"
            modelfile.write_text("FROM x.gguf", encoding="utf-8")

            def fake_run(cmd, **kwargs):
                return FakeCompletedProcess(1, stderr="model not found")

            with self.assertRaises(ContractValidationError):
                ollama_export.ollama_create("ryzhuk-smoke:0.1", modelfile, run=fake_run)

    def test_ollama_create_success_returns_name(self) -> None:
        with TemporaryDirectory() as tmp:
            modelfile = Path(tmp) / "Modelfile"
            modelfile.write_text("FROM x.gguf", encoding="utf-8")

            def fake_run(cmd, **kwargs):
                return FakeCompletedProcess(0, stdout="success")

            result = ollama_export.ollama_create(
                "ryzhuk-smoke:0.1", modelfile, run=fake_run
            )
            self.assertEqual(result["name"], "ryzhuk-smoke:0.1")


class TestExportModelEndToEnd(unittest.TestCase):
    def test_export_model_merges_converts_and_creates_with_simulated_stack(
        self,
    ) -> None:
        with TemporaryDirectory() as tmp:
            output_dir = Path(tmp) / "export"
            fake_merged_marker = Path(tmp) / "merged-called"

            def fake_prepare(base_model_id, out_dir, *, adapter_dir=None):
                Path(out_dir).mkdir(parents=True, exist_ok=True)
                fake_merged_marker.write_text(
                    f"{base_model_id}:{adapter_dir}", encoding="utf-8"
                )
                return Path(out_dir)

            def fake_convert(merged_dir, gguf_path, **kwargs):
                Path(gguf_path).parent.mkdir(parents=True, exist_ok=True)
                Path(gguf_path).write_bytes(b"gguf-bytes")
                return Path(gguf_path)

            def fake_create(name, modelfile_path, **kwargs):
                return {"name": name, "stdout": "ok"}

            with (
                mock.patch.object(
                    ollama_export, "prepare_safetensors", side_effect=fake_prepare
                ),
                mock.patch.object(
                    ollama_export, "convert_to_gguf", side_effect=fake_convert
                ),
                mock.patch.object(
                    ollama_export, "ollama_create", side_effect=fake_create
                ),
            ):
                result = ollama_export.export_model(
                    "Qwen/Qwen2.5-0.5B-Instruct",
                    output_dir,
                    "ryzhuk-smoke:0.1",
                    adapter_dir=Path(tmp) / "adapter",
                )
            self.assertEqual(result["ollamaName"], "ryzhuk-smoke:0.1")
            self.assertTrue(fake_merged_marker.exists())
            self.assertEqual(len(result["ggufHash"]), 64)


if __name__ == "__main__":
    unittest.main()
