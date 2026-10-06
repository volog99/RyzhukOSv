"""Governed model compute/release bridge."""

from dataclasses import dataclass

@dataclass(frozen=True)
class ModelComputePlan:
    target: str
    required_vram_gb: float
    required_ram_gb: float
    reason: str
    lease_id: str = ""

    def to_dict(self) -> dict:
        return {"target": self.target, "requiredVramGb": self.required_vram_gb, "requiredRamGb": self.required_ram_gb, "reason": self.reason, "leaseId": self.lease_id}
