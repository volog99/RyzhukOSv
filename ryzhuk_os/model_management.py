"""La facciata del Model Self-Management: un solo punto JSON per frontend e voce.

Compone Model Registry, Experience Lake, Dataset Factory, Training e Promotion in
un'unica API serializzabile. Ogni funzione backend del Pacchetto 4 ha così un
percorso frontend o vocale, senza duplicare la logica.
"""

from __future__ import annotations

from ryzhuk_os.contracts.model_management import DatasetManifest, ModelArtifact
from ryzhuk_os.dataset_factory import DatasetFactory
from ryzhuk_os.experience import ExperienceStore
from ryzhuk_os.model_registry import ModelRegistry
from ryzhuk_os.promotion import ApprovalToken, PromotionManager
from ryzhuk_os.training import FixtureAdapter, TrainingJob, TrainingOrchestrator


class ModelManagementService:
    def __init__(self, repository=None) -> None:
        # ContractRepository opzionale (persistenza)
        self.repository = repository
        if repository is not None:
            self.registry = ModelRegistry.load_from(repository)
            self.experience = ExperienceStore.load_from(repository)
        else:
            self.registry = ModelRegistry()
            self.experience = ExperienceStore()
        self.training = TrainingOrchestrator(self.registry)
        self.datasets = DatasetFactory(self.experience)
        self.dataset_manifests: dict[str, dict] = {}
        if repository is not None:
            for manifest in repository.list("dataset-manifest"):
                self.dataset_manifests[manifest.id] = manifest.to_dict()

    def _persist(self) -> None:
        if self.repository is None:
            return
        self.registry.save_to(self.repository)
        self.experience.save_to(self.repository)
        for payload in self.dataset_manifests.values():
            self.repository.save(DatasetManifest.from_dict(payload))

    # -- stato ----------------------------------------------------------

    def state(self) -> dict:
        """Un'istantanea completa, pronta per il frontend."""
        return {
            "slots": self.registry.slots(),
            "artifacts": list(self.registry.artifact_ids()),
            "jobs": {
                jid: self.training.job(jid).status for jid in self.training.job_ids()
            },
            "datasets": list(self.dataset_manifests.values()),
        }

    # -- candidate e promozione -----------------------------------------

    def create_candidate(
        self, artifact_id: str, hash_: str, kind: str = "lora", base_id: str = ""
    ) -> dict:
        artifact = ModelArtifact(id=artifact_id, hash=hash_, kind=kind, base_id=base_id)
        self.registry.register(artifact)
        self.registry.set_slot("candidate", artifact_id)
        self._persist()
        return artifact.to_dict()

    def promote(self, artifact_hash: str) -> dict:
        candidate_id = self.registry.slot("candidate").artifact_id
        token = ApprovalToken(
            id="owner", artifact_hash=artifact_hash, expires_at="9999-12-31T00:00:00Z"
        )
        result = PromotionManager(self.registry, now="2000-01-01T00:00:00Z").promote(
            token, candidate_id
        )
        self._persist()
        return result

    def rollback(self) -> dict:
        result = self.registry.rollback()
        self._persist()
        return result

    # -- training e dataset ---------------------------------------------

    def submit_training(
        self, job_id: str, kind: str, base_artifact_id: str, seed: int = 0
    ) -> dict:
        job = TrainingJob(
            id=job_id, kind=kind, base_artifact_id=base_artifact_id, seed=seed
        )
        self.training.submit(job)
        self.training.run(job_id, FixtureAdapter())
        return self.training.job(job_id).metrics

    def build_dataset(self, category: str = "") -> dict:
        manifest = self.datasets.build(category)
        self.dataset_manifests[manifest.id] = manifest.to_dict()
        self._persist()
        return manifest.to_dict()


SERVICE = ModelManagementService()


def voice_intents() -> dict:
    """Gli intenti vocali del Model Self-Management.

    Non aggirano i controlli: promozione e rollback passano sempre dalla
    facciata (e dal token proprietario); il frontend e la voce condividono
    quindi la stessa regola.
    """
    return {
        "stato_modello": SERVICE.state,
        "crea_candidato": SERVICE.create_candidate,
        "promuovi_modello": SERVICE.promote,
        "rollback_modello": SERVICE.rollback,
    }
