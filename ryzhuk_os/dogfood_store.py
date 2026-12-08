"""I cambiamenti dogfooding (§19) come contratti versionati.

Le regole di transizione vivono in ``ryzhuk_os.dogfooding`` (branch dedicato,
reviewer indipendente, staging, misure prima/dopo). Qui c'e' il ponte con lo
stato autorevole: ogni passo viene validato dalle regole e poi salvato come
contratto, con la sua revisione.
"""

from __future__ import annotations

from typing import Any

from ryzhuk_os.contracts.common import ContractConflict, ContractValidationError, utc_now
from ryzhuk_os.contracts.dogfood import STAGES, DogfoodChangeRecord
from ryzhuk_os.dogfooding import (
    ChangeStage,
    DogfoodChange,
    approve,
    assign_reviewer,
    create_branch,
    new_change,
    promote_to_staging,
    record_metrics,
    regressed,
    submit_review,
)

CHANGE_TYPE = DogfoodChangeRecord.CONTRACT_TYPE

STEPS = (
    "branch",
    "reviewer",
    "review",
    "stage",
    "metrics",
    "approve",
)


def _to_domain(record: DogfoodChangeRecord) -> DogfoodChange:
    return DogfoodChange(
        id=record.id,
        project=record.project,
        branch=record.branch,
        description=record.description,
        author=record.author,
        reviewer=record.reviewer,
        stage=ChangeStage(record.stage),
        baseline_metrics=dict(record.baseline_metrics),
        variant_metrics=dict(record.variant_metrics),
        note=record.note,
        measurement_ref=record.measurement_ref,
        approver=record.approver,
        revision=record.revision,
    )


def _to_record(
    change: DogfoodChange, previous: DogfoodChangeRecord | None
) -> DogfoodChangeRecord:
    return DogfoodChangeRecord(
        id=change.id,
        project=change.project,
        branch=change.branch,
        description=change.description,
        author=change.author,
        reviewer=change.reviewer,
        stage=change.stage.value,
        baseline_metrics=dict(change.baseline_metrics),
        variant_metrics=dict(change.variant_metrics),
        note=change.note,
        measurement_ref=change.measurement_ref,
        approver=change.approver,
        revision=change.revision,
        created_at=previous.created_at if previous else utc_now(),
        schema_version=previous.schema_version if previous else "1.0",
    )


class DogfoodStore:
    """L'elenco dei cambiamenti, con i passi consentiti dal ciclo di vita."""

    def __init__(self, contracts: Any) -> None:
        self._contracts = contracts

    def changes(self) -> list[DogfoodChangeRecord]:
        return sorted(
            self._contracts.list(CHANGE_TYPE), key=lambda item: item.created_at
        )

    def get(self, change_id: str) -> DogfoodChangeRecord | None:
        return self._contracts.get(CHANGE_TYPE, change_id)

    def create(
        self,
        *,
        change_id: str,
        project: str,
        branch: str,
        description: str,
        author: str,
    ) -> DogfoodChangeRecord:
        """Un cambiamento nasce su un branch dedicato, mai su uno protetto."""
        if self.get(change_id) is not None:
            raise ContractValidationError("esiste gia' un cambiamento con questo id")
        change = new_change(change_id, project, branch, description, author)
        return self._save(change, None)

    def step(
        self, change_id: str, action: str, *, expected_revision: int | None = None, **payload: Any,
    ) -> DogfoodChangeRecord:
        """Applica il passo alla revisione che l'operatore ha verificato."""
        record = self.get(change_id)
        if record is None:
            raise ContractValidationError("cambiamento sconosciuto: " + change_id)
        if expected_revision is not None and record.revision != expected_revision:
            raise ContractConflict("cambiamento aggiornato dopo la verifica")
        if action not in STEPS:
            raise ContractValidationError("passo sconosciuto: " + str(action))
        change = _to_domain(record)
        if action == "branch":
            change = create_branch(change)
        elif action == "reviewer":
            change = assign_reviewer(change, str(payload.get("reviewer") or ""))
        elif action == "review":
            change = submit_review(
                change,
                str(payload.get("reviewer") or ""),
                bool(payload.get("approved")),
                str(payload.get("note") or ""),
            )
        elif action == "stage":
            change = promote_to_staging(change)
        elif action == "metrics":
            change = record_metrics(
                change,
                dict(payload.get("baseline") or {}),
                dict(payload.get("variant") or {}),
                reference=str(payload.get("reference") or ""),
            )
        else:
            change = approve(change, str(payload.get("approver") or ""))
        return self._save(change, record)

    def _save(
        self, change: DogfoodChange, previous: DogfoodChangeRecord | None
    ) -> DogfoodChangeRecord:
        record = _to_record(change, previous)
        self._contracts.save(
            record, expected_revision=previous.revision if previous else 0
        )
        saved = self.get(change.id)
        if saved is None:
            raise ContractValidationError("cambiamento non salvato: " + change.id)
        return saved

    def status(self, change_id: str) -> dict:
        """Un cambiamento con i passi che gli restano e l'esito delle misure."""
        record = self.get(change_id)
        if record is None:
            raise ContractValidationError("cambiamento sconosciuto: " + change_id)
        return {
            "change": record.to_dict(),
            "nextSteps": list(_next_steps(ChangeStage(record.stage))),
            "regression": (
                regressed(_to_domain(record), {}) if record.variant_metrics else False
            ),
        }


def _next_steps(stage: ChangeStage) -> tuple[str, ...]:
    if stage is ChangeStage.PROPOSED:
        return ("branch",)
    if stage is ChangeStage.BRANCHED:
        return ("reviewer",)
    if stage is ChangeStage.REVIEWED:
        return ("stage",)
    if stage is ChangeStage.STAGED:
        return ("metrics",)
    if stage is ChangeStage.MEASURED:
        return ("approve",)
    return ()


def stages() -> tuple[str, ...]:
    return STAGES
