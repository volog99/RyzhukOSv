"""Il router locale → cloud: esegue in cloud ciò che locale non può.

La funzione progettata: un job di training viene stimato in VRAM/RAM; se sta
nella macchina locale si esegue qui, altrimenti si delega alla GPU remota entro
una `RemoteComputeLease`. Lo stimatore è deterministico e dichiarato.
"""

from __future__ import annotations


def estimate_training_vram(
    params: int, bytes_per_param: int = 2, overhead_factor: float = 4.0
) -> float:
    """Stima la VRAM in GB per un training LoRA (pesi + gradiente + ottimizzatore + attivazioni)."""
    return round(params * bytes_per_param * overhead_factor / (1024**3), 2)


def decide(
    local_vram_gb: float, local_ram_gb: float, required_vram_gb: float, required_ram_gb: float
) -> str:
    if required_vram_gb <= local_vram_gb and required_ram_gb <= local_ram_gb:
        return "local"
    return "remote"


class ComputeRouter:
    def __init__(self, local_vram_gb: float, local_ram_gb: float) -> None:
        self.local_vram_gb = local_vram_gb
        self.local_ram_gb = local_ram_gb

    def route(self, job: dict) -> str:
        """job: {vramGb, ramGb} → 'local' o 'remote'."""
        return decide(
            self.local_vram_gb,
            self.local_ram_gb,
            float(job.get("vramGb", 0)),
            float(job.get("ramGb", 0)),
        )

    def route_training(self, params: int, bytes_per_param: int = 2) -> str:
        """Decide per un job di training dati i parametri del modello."""
        vram = estimate_training_vram(params, bytes_per_param)
        return "local" if vram <= self.local_vram_gb else "remote"
