"""Deterministic local/remote compute admission.

Routing decides only where a workload may run. Remote execution still requires
an explicit RemoteComputeLease and a provider adapter.
"""

from __future__ import annotations

from dataclasses import dataclass

from ryzhuk_os.contracts.model_management import RemoteComputeLease
from ryzhuk_os.remote_executor import require_lease


def estimate_training_vram(
    params: int, bytes_per_param: int = 2, overhead_factor: float = 4.0
) -> float:
    if params < 0 or bytes_per_param <= 0 or overhead_factor <= 0:
        raise ValueError("invalid training estimate")
    return round(params * bytes_per_param * overhead_factor / (1024**3), 2)


def decide(
    local_vram_gb: float,
    local_ram_gb: float,
    required_vram_gb: float,
    required_ram_gb: float,
) -> str:
    return (
        "local"
        if required_vram_gb <= local_vram_gb and required_ram_gb <= local_ram_gb
        else "remote"
    )


@dataclass(frozen=True)
class ComputeDecision:
    target: str
    required_vram_gb: float
    required_ram_gb: float
    reason: str


class ComputeRouter:
    def __init__(self, local_vram_gb: float, local_ram_gb: float) -> None:
        if local_vram_gb < 0 or local_ram_gb < 0:
            raise ValueError("local capacity cannot be negative")
        self.local_vram_gb, self.local_ram_gb = local_vram_gb, local_ram_gb

    def route(self, job: dict) -> str:
        return decide(
            self.local_vram_gb,
            self.local_ram_gb,
            float(job.get("vramGb", 0)),
            float(job.get("ramGb", 0)),
        )

    def plan(self, job: dict) -> ComputeDecision:
        v = float(job.get("vramGb", 0))
        r = float(job.get("ramGb", 0))
        target = decide(self.local_vram_gb, self.local_ram_gb, v, r)
        return ComputeDecision(
            target,
            v,
            r,
            "fits local capacity" if target == "local" else "local capacity exceeded",
        )

    def route_training(self, params: int, bytes_per_param: int = 2) -> str:
        return (
            "local"
            if estimate_training_vram(params, bytes_per_param) <= self.local_vram_gb
            else "remote"
        )

    def require_remote_lease(
        self, decision: ComputeDecision, lease: RemoteComputeLease | None
    ) -> RemoteComputeLease | None:
        if decision.target != "remote":
            return None
        return require_lease(lease)
