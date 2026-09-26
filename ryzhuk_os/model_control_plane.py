"""Il Model Control Plane: le operazioni di self-management del modello.

Ogni operazione passa dal Capability Broker (per una sola via, mai scorciatoie):
il broker può negare un'operazione per scope/permesso. Promozione e rollback
richiedono inoltre il proprietario. Ogni azione viene registrata nell'audit.
"""

from __future__ import annotations

from typing import Callable

from ryzhuk_os.contracts.model_management import ModelArtifact
from ryzhuk_os.model_registry import ModelRegistry


class Denied(RuntimeError):
    """L'operazione è stata negata dal Capability Broker o dalle policy."""


class ModelControlPlane:
    def __init__(
        self,
        registry: ModelRegistry,
        broker,
        owner: Callable[[], bool] = lambda: False,
    ) -> None:
        self.registry = registry
        self.broker = broker  # con .check(operation) che alza Denied
        self.owner = owner  # () -> bool
        self.audit: list[dict] = []
        self._archived: set[str] = set()

    def _run(self, operation: str, fn: Callable):
        self.broker.check(operation)
        result = fn()
        self.audit.append({"operation": operation, "ok": True})
        return result

    def _require_owner(self) -> None:
        if not self.owner():
            raise Denied("solo il proprietario può eseguire questa operazione")

    # -- operazioni -----------------------------------------------------

    def inspect_model(self) -> dict:
        """Lo stato attuale di slot e artefatti, in sola lettura."""
        return self._run("inspect_model", lambda: self.registry.slots())

    def create_candidate(self, artifact: ModelArtifact) -> ModelArtifact:
        """Registra un artefatto e lo mette nello slot Candidate."""

        def apply() -> ModelArtifact:
            self.registry.register(artifact)
            self.registry.set_slot("candidate", artifact.id)
            return artifact

        return self._run("create_candidate", apply)

    def promote_candidate(self) -> dict:
        """Promuove Candidate a Stable. Solo il proprietario."""
        self._require_owner()
        return self._run("promote_candidate", lambda: self.registry.promote(True))

    def rollback_model(self) -> dict:
        """Ripristina Recovery su Stable. Solo il proprietario."""
        self._require_owner()
        return self._run("rollback_model", lambda: self.registry.rollback())

    def archive_experiment(self, experiment_id: str) -> dict:
        """Archivia un esperimento. Idempotente: ri-archiviare non cambia nulla."""

        def apply() -> dict:
            self._archived.add(experiment_id)
            return {"archived": experiment_id}

        return self._run("archive_experiment", apply)

    def is_archived(self, experiment_id: str) -> bool:
        return experiment_id in self._archived
