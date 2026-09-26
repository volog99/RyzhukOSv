"""Promozione, monitoraggio canary e rollback.

Un token di approvazione proprietario ha scadenza ed è legato all'hash esatto
dell'artefatto da promuovere. La promozione è atomica (Candidate → Stable, il
vecchio Stable → Recovery). Dopo la promozione, il comportamento canary viene
monitorato: una regressione critica attiva il rollback automatico.
"""

from __future__ import annotations

from dataclasses import dataclass

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.model_evaluation import blocks_promotion, compare
from ryzhuk_os.model_registry import ModelRegistry


@dataclass(frozen=True)
class ApprovalToken:
    id: str
    artifact_hash: str
    expires_at: str

    def is_valid(self, artifact_hash: str, now: str) -> bool:
        return self.artifact_hash == artifact_hash and self.expires_at > now


class PromotionManager:
    def __init__(self, registry: ModelRegistry, now: str) -> None:
        self.registry = registry
        self.now = now

    def promote(self, token: ApprovalToken, candidate_id: str) -> dict:
        """Promuove Candidate, solo con token valido legato all'hash dell'artefatto."""
        artifact = self.registry.artifact(candidate_id)
        if artifact is None:
            raise ContractValidationError("unknown candidate artifact: " + candidate_id)
        if not token.is_valid(artifact.hash, self.now):
            raise ContractValidationError("invalid or expired approval token")
        return self.registry.promote(owner_approved=True)

    def monitor_canary(self, stable: dict, candidate: dict) -> dict:
        """Confronta il canary; una regressione critica attiva il rollback."""
        result = compare(stable, candidate)
        if blocks_promotion(result):
            self.registry.rollback()
            return {"rolled_back": True, **result}
        return {"rolled_back": False, **result}
