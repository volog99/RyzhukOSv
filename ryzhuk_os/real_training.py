"""L'adapter di training reale (PEFT/LoRA) con fallback a fixture.

Quando torch e peft sono installati, applica LoRA reale e fa passi di training
veri (eventualmente su GPU). Altrimenti il factory `make_adapter` restituisce il
`FixtureAdapter` deterministico. Il test reale usa un modello minuscolo, senza
scaricare pesi.
"""

from __future__ import annotations

import importlib.util


def real_available() -> bool:
    return (
        importlib.util.find_spec("torch") is not None
        and importlib.util.find_spec("peft") is not None
    )


def device_name() -> str:
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


def cuda_available() -> bool:
    """False anche quando torch manca: mai un'eccezione al chiamante."""
    if importlib.util.find_spec("torch") is None:
        return False
    import torch

    return bool(torch.cuda.is_available())


def bitsandbytes_available() -> bool:
    return importlib.util.find_spec("bitsandbytes") is not None


class RealLoRAAdapter:
    """Applica LoRA reale a un modello torch e fa passi di training veri."""

    def apply_lora(
        self,
        base_model,
        r: int = 4,
        alpha: int = 8,
        target_modules: tuple[str, ...] = ("linear",),
    ):
        from peft import LoraConfig, get_peft_model

        config = LoraConfig(
            r=r, lora_alpha=alpha, target_modules=list(target_modules), bias="none"
        )
        return get_peft_model(base_model, config)

    def trainable_params(self, peft_model) -> int:
        return sum(p.numel() for p in peft_model.parameters() if p.requires_grad)

    def train_step(self, model, optimizer, criterion, x, y) -> float:
        import torch

        device = torch.device(device_name())
        model = model.to(device)
        x = x.to(device)
        y = y.to(device)
        model.train()
        optimizer.zero_grad()
        out = model(x)
        loss = criterion(out, y)
        loss.backward()
        optimizer.step()
        return float(loss.item())


def make_adapter(kind: str):
    """Il factory: adapter reale se possibile, altrimenti fixture."""
    from ryzhuk_os.training import FixtureAdapter

    if kind in ("lora", "qlora") and real_available():
        return RealLoRAAdapter()
    return FixtureAdapter()
