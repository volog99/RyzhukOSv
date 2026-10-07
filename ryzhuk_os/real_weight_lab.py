"""Optional real GGUF conversion/quantization bridge.

Uses the existing pinned llama.cpp conversion path. No automatic download or
execution is performed here; the caller must provide the already prepared model
directory and explicit output path. Registry publication is Candidate-only.
"""

from __future__ import annotations

from pathlib import Path

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.model_management import ModelArtifact
from ryzhuk_os.model_lab.ollama_export import (
    DEFAULT_LLAMA_CPP_DIR,
    convert_to_gguf,
    sha256_file,
)
from ryzhuk_os.model_registry import ModelRegistry


class RealWeightLab:
    def __init__(self, registry: ModelRegistry) -> None:
        self.registry = registry

    def convert(
        self,
        base_id: str,
        merged_dir: Path,
        output_id: str,
        output_path: Path,
        *,
        outtype: str = "f16",
        llama_cpp_dir: Path = DEFAULT_LLAMA_CPP_DIR,
    ) -> ModelArtifact:
        base = self.registry.artifact(base_id)
        if base is None:
            raise ContractValidationError("unknown base artifact: " + base_id)
        convert_to_gguf(
            Path(merged_dir),
            Path(output_path),
            llama_cpp_dir=llama_cpp_dir,
            outtype=outtype,
        )
        digest = sha256_file(Path(output_path))
        artifact = ModelArtifact(
            id=output_id,
            hash=digest,
            kind="gguf",
            base_id=base_id,
            path=str(output_path),
            provenance=(base_id, digest),
        )
        self.registry.register(artifact)
        self.registry.set_slot("candidate", output_id)
        return artifact

    def quantize(
        self,
        base_id: str,
        merged_dir: Path,
        output_id: str,
        output_path: Path,
        bits: int,
        *,
        llama_cpp_dir: Path = DEFAULT_LLAMA_CPP_DIR,
    ) -> ModelArtifact:
        if bits not in {2, 3, 4, 5, 6, 8, 16}:
            raise ContractValidationError("unsupported GGUF quantization")
        mapping = {
            2: "q2_k",
            3: "q3_k_m",
            4: "q4_k_m",
            5: "q5_k_m",
            6: "q6_k",
            8: "q8_0",
            16: "f16",
        }
        return self.convert(
            base_id,
            merged_dir,
            output_id,
            output_path,
            outtype=mapping[bits],
            llama_cpp_dir=llama_cpp_dir,
        )
