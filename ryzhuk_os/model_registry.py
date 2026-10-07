"""Il Model Registry: artefatti content-addressed e slot Stable/Candidate/Recovery.

Stable e Recovery sono protetti; Candidate è modificabile. La promozione è
atomica (Candidate → Stable, il vecchio Stable → Recovery) e richiede
l'approvazione del proprietario. Lo stesso artefatto non può stare in due slot
che devono restare distinti.
"""

from __future__ import annotations

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.model_management import (
    SLOTS,
    ModelArtifact,
    ModelSlot,
)


class ModelRegistry:
    def __init__(self) -> None:
        self._artifacts: dict[str, ModelArtifact] = {}
        self._slots: dict[str, str] = {slot: "" for slot in SLOTS}

    # -- artefatti ------------------------------------------------------

    def register(self, artifact: ModelArtifact) -> ModelArtifact:
        """Registra un artefatto; stesso id con hash diverso è rifiutato."""
        existing = self._artifacts.get(artifact.id)
        if existing is not None and existing.hash != artifact.hash:
            raise ContractValidationError(
                "artifact id already registered with a different hash"
            )
        self._artifacts[artifact.id] = artifact
        return artifact

    def artifact(self, artifact_id: str) -> ModelArtifact | None:
        return self._artifacts.get(artifact_id)

    def artifact_ids(self) -> tuple[str, ...]:
        return tuple(self._artifacts)

    def lineage(self, artifact_id: str) -> tuple[str, ...]:
        """La catena base → … → artefatto, dal più recente al più vecchio."""
        chain: list[str] = []
        seen: set[str] = set()
        current = self._artifacts.get(artifact_id)
        while current is not None and current.id not in seen:
            seen.add(current.id)
            chain.append(current.id)
            current = self._artifacts.get(current.base_id) if current.base_id else None
        return tuple(chain)

    # -- slot -----------------------------------------------------------

    def slot(self, slot_id: str) -> ModelSlot:
        return ModelSlot(id=slot_id, artifact_id=self._slots.get(slot_id, ""))

    def slots(self) -> dict[str, str]:
        return dict(self._slots)

    def set_slot(self, slot_id: str, artifact_id: str) -> ModelSlot:
        """Imposta uno slot, rispettando la regola degli slot distinti."""
        if slot_id not in SLOTS:
            raise ContractValidationError("unknown slot: " + slot_id)
        if artifact_id and artifact_id not in self._artifacts:
            raise ContractValidationError("unknown artifact: " + artifact_id)
        for other, other_artifact in self._slots.items():
            if other != slot_id and artifact_id and other_artifact == artifact_id:
                raise ContractValidationError(
                    f"artifact {artifact_id} is already in slot {other}"
                )
        self._slots[slot_id] = artifact_id
        return self.slot(slot_id)

    # -- promozione e rollback ------------------------------------------

    def promote(self, owner_approved: bool) -> dict[str, str]:
        """Promuove Candidate a Stable; il vecchio Stable diventa Recovery."""
        if not owner_approved:
            raise ContractValidationError("promotion requires owner approval")
        candidate = self._slots["candidate"]
        if not candidate:
            raise ContractValidationError("no candidate to promote")
        old_stable = self._slots["stable"]
        if candidate == old_stable:
            raise ContractValidationError("candidate is already stable")
        # scambio atomico: un solo aggiornamento coerente
        self._slots["recovery"] = old_stable
        self._slots["stable"] = candidate
        self._slots["candidate"] = ""
        return dict(self._slots)

    def rollback(self) -> dict[str, str]:
        """Ripristina Recovery su Stable."""
        recovery = self._slots["recovery"]
        if not recovery:
            raise ContractValidationError("no recovery to roll back to")
        self._slots["stable"] = recovery
        return dict(self._slots)

    # -- persistenza ----------------------------------------------------

    def save_to(self, repository) -> None:
        for artifact in self._artifacts.values():
            repository.save(artifact)
        for slot_id, artifact_id in self._slots.items():
            repository.save(ModelSlot(id=slot_id, artifact_id=artifact_id))

    @classmethod
    def load_from(cls, repository) -> "ModelRegistry":
        registry = cls()
        for artifact in repository.list(ModelArtifact.CONTRACT_TYPE):
            registry._artifacts[artifact.id] = artifact
        for slot in repository.list(ModelSlot.CONTRACT_TYPE):
            registry._slots[slot.id] = slot.artifact_id
        return registry
