"""Processo figlio di addestramento reale LoRA/QLoRA (T-011b, RFC-002 SS3.2).

Eseguibile come `python -m ryzhuk_os.model_lab.train_lora <recipe.json> <output_dir>`.
QLoRA 4 bit se `bitsandbytes` e' importabile, altrimenti LoRA bf16 (percorso
verificato dallo spike in C:\\Users\\volob\\rz-spike\\spike.py). Righe JSON di
avanzamento (passo, loss, VRAM) su stdout e su `output_dir/progress.jsonl`;
checkpoint periodici in `output_dir/checkpoint` con ripresa automatica.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

DEFAULT_BASE_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"
DEFAULT_STEPS = 30
DEFAULT_CHECKPOINT_EVERY = 5
TARGET_MODULES = ("q_proj", "k_proj", "v_proj", "o_proj")


def log(payload: dict) -> None:
    print(json.dumps(payload), flush=True)


def load_recipe(recipe_path: Path) -> dict:
    return json.loads(recipe_path.read_text(encoding="utf-8"))


def load_dataset(dataset_path: Path) -> list[tuple[str, str]]:
    """Formato messaggi: {"messages":[{"role":"user",...},{"role":"assistant",...}]}."""
    pairs: list[tuple[str, str]] = []
    with dataset_path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            messages = row["messages"]
            user = next(m["content"] for m in messages if m["role"] == "user")
            assistant = next(m["content"] for m in messages if m["role"] == "assistant")
            pairs.append((user, assistant))
    if not pairs:
        raise ValueError("dataset vuoto: nessun esempio messages trovato")
    return pairs


def write_checkpoint_state(checkpoint_dir: Path, step: int) -> None:
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    tmp = checkpoint_dir / "state.json.tmp"
    tmp.write_text(json.dumps({"step": step, "valid": True}), encoding="utf-8")
    os.replace(tmp, checkpoint_dir / "state.json")


def read_checkpoint_state(checkpoint_dir: Path) -> int | None:
    state_path = checkpoint_dir / "state.json"
    if not state_path.exists():
        return None
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if not data.get("valid"):
        return None
    step = data.get("step")
    return step if isinstance(step, int) else None


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("uso: train_lora.py <recipe.json> <output_dir>", file=sys.stderr)
        return 2
    recipe_path, output_dir = Path(argv[0]), Path(argv[1])
    recipe = load_recipe(recipe_path)
    parameters = recipe.get("parameters", {})
    base_model = parameters.get("baseModel", DEFAULT_BASE_MODEL)
    steps = int(parameters.get("steps", DEFAULT_STEPS))
    checkpoint_every = max(
        1, int(parameters.get("checkpointEvery", DEFAULT_CHECKPOINT_EVERY))
    )
    dataset_path = Path(parameters["datasetPath"])

    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import AutoTokenizer

    from ryzhuk_os.model_lab.contracts import is_qwen3_5_family

    try:
        import bitsandbytes  # noqa: F401

        quantized = True
    except ImportError:
        quantized = False
    if quantized and is_qwen3_5_family(base_model):
        # ADR-096 (T-042, requisito 5): la famiglia Qwen3.5 rifiuta QLoRA anche
        # se bitsandbytes e' installato; il rifiuto "vero" e' gia' in
        # `ModelLabService.preflight` (kind='qlora'), questa e' la seconda
        # linea di difesa per chi esegue questo script direttamente.
        quantized = False
        log(
            {
                "stage": "info",
                "message": "ADR-096: qwen3_5, forzato LoRA bf16 (mai QLoRA)",
            }
        )

    checkpoint_dir = output_dir / "checkpoint"
    resume_step = read_checkpoint_state(checkpoint_dir)
    device = "cuda" if torch.cuda.is_available() else "cpu"

    tokenizer = AutoTokenizer.from_pretrained(base_model)
    lora_config = LoraConfig(
        r=8,
        lora_alpha=16,
        lora_dropout=0.05,
        target_modules=list(TARGET_MODULES),
        task_type="CAUSAL_LM",
    )
    if resume_step is not None:
        base = _load_base(base_model, device, quantized, torch)
        model = PeftModel.from_pretrained(
            base, str(checkpoint_dir / "adapter"), is_trainable=True
        )
        start_step = resume_step
        log({"stage": "resumed", "fromStep": start_step})
    else:
        model = get_peft_model(
            _load_base(base_model, device, quantized, torch), lora_config
        )
        start_step = 0

    data = load_dataset(dataset_path)
    optimizer = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad], lr=2e-4
    )
    model.train()

    for step in range(start_step, steps):
        question, answer = data[step % len(data)]
        text = tokenizer.apply_chat_template(
            [
                {"role": "user", "content": question},
                {"role": "assistant", "content": answer},
            ],
            tokenize=False,
        )
        encoded = tokenizer(text, return_tensors="pt").to(device)
        outputs = model(**encoded, labels=encoded["input_ids"])
        outputs.loss.backward()
        optimizer.step()
        optimizer.zero_grad()
        vram_gb = (
            round(torch.cuda.max_memory_allocated() / 1e9, 3)
            if device == "cuda"
            else 0.0
        )
        progress = {
            "step": step,
            "loss": round(outputs.loss.item(), 4),
            "vramPeakGb": vram_gb,
        }
        log(progress)
        _append_progress_file(output_dir, progress)
        if (step + 1) % checkpoint_every == 0 or step == steps - 1:
            model.save_pretrained(str(checkpoint_dir / "adapter"))
            write_checkpoint_state(checkpoint_dir, step + 1)

    adapter_path = output_dir / "adapter"
    model.save_pretrained(str(adapter_path))
    tokenizer.save_pretrained(str(adapter_path))
    final_loss = progress["loss"] if steps > start_step else None
    log(
        {
            "stage": "completed",
            "finalLoss": final_loss,
            "adapterPath": str(adapter_path),
        }
    )
    return 0


def _load_base(base_model: str, device: str, quantized: bool, torch_module):
    from transformers import AutoModelForCausalLM

    if quantized and device == "cuda":
        from peft import prepare_model_for_kbit_training
        from transformers import BitsAndBytesConfig

        bnb = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch_module.bfloat16,
        )
        base = AutoModelForCausalLM.from_pretrained(
            base_model, quantization_config=bnb, device_map="cuda"
        )
        return prepare_model_for_kbit_training(base)
    dtype = torch_module.bfloat16 if device == "cuda" else torch_module.float32
    base = AutoModelForCausalLM.from_pretrained(base_model, torch_dtype=dtype)
    # transformers tipizza `.to` con un wrapper il cui primo argomento risulta il
    # modello stesso: mypy lo legge male; la chiamata a runtime e' corretta.
    return base.to(device)  # type: ignore[arg-type, unused-ignore]


def _append_progress_file(output_dir: Path, progress: dict) -> None:
    with (output_dir / "progress.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(progress) + "\n")


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception as error:  # noqa: BLE001 - un errore esplicito, mai un crash muto
        print(
            json.dumps({"stage": "error", "message": str(error)}),
            file=sys.stderr,
            flush=True,
        )
        raise SystemExit(1) from error
