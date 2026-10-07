"""Revoca: blocca l'uso futuro dei dati revocati e riporta i derivati colpiti.

La revoca invalida i dataset che includono la sorgente revocata e segnala i
modelli addestrati su quei dataset. Non dichiara mai eliminazione a livello di
pesi: propone rebuild, rollback o riaddestramento quando la rimozione non è
dimostrabile.
"""

from __future__ import annotations

from ryzhuk_os.contracts.model_management import DatasetManifest


class RevocationTracker:
    def __init__(self) -> None:
        self._revoked: set[str] = set()

    def revoke(self, source_id: str) -> None:
        self._revoked.add(source_id)

    def revoked_count(self) -> int:
        return len(self._revoked)

    def is_revoked(self, source_id: str) -> bool:
        return source_id in self._revoked

    def dataset_affected(self, manifest: DatasetManifest) -> bool:
        return any(s in self._revoked for s in manifest.sources)

    def impact_report(
        self, manifests: list[DatasetManifest], models: dict[str, tuple[str, ...]]
    ) -> dict:
        """models: model_id -> dataset di cui dipende. Non dichiara cancellazione dai pesi."""
        affected_datasets = [m.id for m in manifests if self.dataset_affected(m)]
        affected_models = [
            mid
            for mid, deps in models.items()
            if any(d in affected_datasets for d in deps)
        ]
        return {
            "affected_datasets": affected_datasets,
            "affected_models": affected_models,
            "action": "rebuild" if affected_datasets else "none",
            "weight_deletion_claimed": False,
        }
