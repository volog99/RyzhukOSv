"""Esportazione reale di un modello (base o base+adapter) in Ollama (T-011c).

Percorso verificato dallo spike (`rz-spike/gguf.ps1`): fusione adapter+base con
`peft` -> safetensors, conversione GGUF con `convert_hf_to_gguf.py` di
llama.cpp a un commit fissato (clone ordinario in `data/tools/llama.cpp`,
nessun pacchetto nuovo), poi `ollama create` da un Modelfile `FROM <gguf>`.
L'import diretto di safetensors Qwen2 in Ollama passa dal motore MLX e non
funziona: si passa sempre da qui.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ryzhuk_os.contracts.common import ContractValidationError

RunFunc = Callable[..., "subprocess.CompletedProcess[str]"]

DEFAULT_LLAMA_CPP_DIR = Path("data") / "tools" / "llama.cpp"
# Commit fissato del clone di llama.cpp usato per convert_hf_to_gguf.py
# (registrato qui perché il repository non porta un sottomodulo git).
PINNED_LLAMA_CPP_COMMIT = (
    # data/tools/llama.cpp, clonato 2026-09-27
    "9adc7f420c37641921b32e326b3d4a538256b878"
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def prepare_safetensors(
    base_model_id: str,
    output_dir: Path,
    *,
    adapter_dir: Path | None = None,
) -> Path:
    """Salva in `output_dir` i safetensors del modello base, fondendo l'adapter se dato."""
    from transformers import AutoModelForCausalLM, AutoTokenizer

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    model: Any = AutoModelForCausalLM.from_pretrained(base_model_id)
    if adapter_dir is not None:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, str(adapter_dir))
        model = model.merge_and_unload()
    model.save_pretrained(str(output_dir))
    tokenizer = AutoTokenizer.from_pretrained(base_model_id)
    tokenizer.save_pretrained(str(output_dir))
    return output_dir


def convert_to_gguf(
    merged_dir: Path,
    gguf_path: Path,
    *,
    llama_cpp_dir: Path = DEFAULT_LLAMA_CPP_DIR,
    outtype: str = "q8_0",
    python_executable: str = "",
    run: RunFunc = subprocess.run,
) -> Path:
    """Converte una directory safetensors in GGUF con convert_hf_to_gguf.py."""
    llama_cpp_dir = Path(llama_cpp_dir)
    script = llama_cpp_dir / "convert_hf_to_gguf.py"
    if not script.exists():
        raise ContractValidationError(
            "llama.cpp non clonato in "
            + str(llama_cpp_dir)
            + " (convert_hf_to_gguf.py assente)"
        )
    gguf_path = Path(gguf_path)
    gguf_path.parent.mkdir(parents=True, exist_ok=True)
    result = run(
        [
            python_executable or sys.executable,
            str(script),
            str(merged_dir),
            "--outtype",
            outtype,
            "--outfile",
            str(gguf_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 or not gguf_path.exists():
        detail = (result.stderr or result.stdout or "")[-2000:]
        raise ContractValidationError("conversione GGUF fallita: " + detail)
    return gguf_path


def write_modelfile(
    gguf_path: Path, modelfile_path: Path, *, template: str = ""
) -> Path:
    modelfile_path = Path(modelfile_path)
    modelfile_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"FROM {gguf_path}"]
    if template:
        lines.append(template)
    modelfile_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return modelfile_path


def ollama_create(
    name: str,
    modelfile_path: Path,
    *,
    ollama_executable: str = "ollama",
    run: RunFunc = subprocess.run,
) -> dict:
    result = run(
        [ollama_executable, "create", name, "-f", str(modelfile_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "")[-2000:]
        raise ContractValidationError("ollama create fallito: " + detail)
    return {"name": name, "stdout": (result.stdout or "")[-2000:]}


def export_model(
    base_model_id: str,
    output_dir: Path,
    ollama_name: str,
    *,
    adapter_dir: Path | None = None,
    template: str = "",
    llama_cpp_dir: Path = DEFAULT_LLAMA_CPP_DIR,
    outtype: str = "q8_0",
    python_executable: str = "",
) -> dict:
    """Fusione (se c'è adapter) -> GGUF -> `ollama create`. Ritorna nome e hash GGUF."""
    output_dir = Path(output_dir)
    merged_dir = output_dir / "merged"
    gguf_path = output_dir / (ollama_name.replace(":", "_").replace("/", "_") + ".gguf")
    modelfile_path = output_dir / "Modelfile"
    prepare_safetensors(base_model_id, merged_dir, adapter_dir=adapter_dir)
    convert_to_gguf(
        merged_dir,
        gguf_path,
        llama_cpp_dir=llama_cpp_dir,
        outtype=outtype,
        python_executable=python_executable,
    )
    write_modelfile(gguf_path, modelfile_path, template=template)
    ollama_create(ollama_name, modelfile_path)
    return {
        "ollamaName": ollama_name,
        "ggufPath": str(gguf_path),
        "ggufHash": sha256_file(gguf_path),
    }
