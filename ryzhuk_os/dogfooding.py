"""Dogfooding RyzhukAI.net (Incremento 8): i meccanismi per task reali su branch.

Nessuna modifica al repository del sito avviene fuori da autorizzazioni
esplicite: ogni cambiamento vive su un branch dedicato, passa da un reviewer
indipendente, attraversa staging e viene misurato prima/dopo. Qui ci sono i
controlli e la registrazione dello stato; l'accesso effettivo al repository
remoto resta un adapter esterno che applica questi vincoli.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from math import isfinite

from ryzhuk_os.contracts.common import ContractValidationError, require_text


class ChangeStage(str, Enum):
    PROPOSED = "proposed"
    BRANCHED = "branched"
    REVIEWED = "reviewed"
    STAGED = "staged"
    MEASURED = "measured"
    APPROVED = "approved"
    REJECTED = "rejected"


PROTECTED_BRANCHES = ("main", "master", "production")


@dataclass(frozen=True)
class DogfoodChange:
    id: str
    project: str
    branch: str
    description: str
    author: str
    reviewer: str = ""
    stage: ChangeStage = ChangeStage.PROPOSED
    baseline_metrics: dict = field(default_factory=dict)
    variant_metrics: dict = field(default_factory=dict)
    note: str = ""
    revision: int = 0
    measurement_ref: str = ""
    approver: str = ""

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("project", self.project)
        require_text("branch", self.branch)
        require_text("description", self.description)
        require_text("author", self.author)
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")


def assert_safe_branch(branch: str) -> None:
    """Un cambiamento non puo' vivere su un branch protetto."""
    cleaned = (branch or "").strip()
    if cleaned.lower().removeprefix("refs/heads/") in PROTECTED_BRANCHES:
        raise ContractValidationError(
            "changes must use a dedicated branch, not " + cleaned
        )


def new_change(
    change_id: str, project: str, branch: str, description: str, author: str
) -> DogfoodChange:
    assert_safe_branch(branch)
    return DogfoodChange(
        id=change_id,
        project=project,
        branch=branch,
        description=description,
        author=author,
    )


def create_branch(change: DogfoodChange) -> DogfoodChange:
    """Il branch dedicato si apre solo dopo la proposta, e mai su uno protetto."""
    if change.stage is not ChangeStage.PROPOSED:
        raise ContractValidationError("only a proposed change opens a branch")
    assert_safe_branch(change.branch)
    return replace(change, stage=ChangeStage.BRANCHED, revision=change.revision + 1)


def assign_reviewer(change: DogfoodChange, reviewer: str) -> DogfoodChange:
    """Il reviewer e' indipendente: non puo' essere l'autore."""
    if change.stage is not ChangeStage.BRANCHED:
        raise ContractValidationError("reviewer assignment requires a branched change")
    reviewer = (reviewer or "").strip()
    if not reviewer:
        raise ContractValidationError("a dogfooding change needs a reviewer")
    if reviewer.lower() == change.author.lower():
        raise ContractValidationError("the reviewer must differ from the author")
    return replace(change, reviewer=reviewer, revision=change.revision + 1)


def submit_review(
    change: DogfoodChange, reviewer: str, approved: bool, note: str = ""
) -> DogfoodChange:
    """Solo il reviewer assegnato puo' esprimere il giudizio."""
    if change.stage is not ChangeStage.BRANCHED or not change.reviewer or change.reviewer != reviewer:
        raise ContractValidationError("only the assigned reviewer can decide")
    if not approved and not note.strip():
        raise ContractValidationError("a rejection needs a reason")
    stage = ChangeStage.REVIEWED if approved else ChangeStage.REJECTED
    return replace(change, stage=stage, note=note.strip(), revision=change.revision + 1)


def promote_to_staging(change: DogfoodChange) -> DogfoodChange:
    """Solo un cambiamento gia' revisionato entra in staging."""
    if change.stage is not ChangeStage.REVIEWED:
        raise ContractValidationError("only a reviewed change can be staged")
    return replace(change, stage=ChangeStage.STAGED, revision=change.revision + 1)


def record_metrics(
    change: DogfoodChange, baseline: dict, variant: dict, *, reference: str = ""
) -> DogfoodChange:
    """Le metriche si registrano su staging: prima e dopo, mai sul branch protetto."""
    if change.stage is not ChangeStage.STAGED and not (
        change.stage is ChangeStage.MEASURED and reference.strip() and not change.measurement_ref
    ):
        raise ContractValidationError("metrics are measured in staging only")
    if not baseline or set(baseline) != set(variant) or len(baseline) > 20:
        raise ContractValidationError("provide the same non-empty metrics before and after")
    for metrics in (baseline, variant):
        for key, value in metrics.items():
            if not isinstance(key, str) or not key.strip() or len(key) > 60:
                raise ContractValidationError("invalid metric name")
            if type(value) not in (int, float) or abs(value) > 1e100 or not isfinite(value):
                raise ContractValidationError("metrics must be finite numbers")
    return replace(
        change,
        stage=ChangeStage.MEASURED,
        baseline_metrics=dict(baseline),
        variant_metrics=dict(variant),
        measurement_ref=reference.strip(),
        revision=change.revision + 1,
    )


def approve(change: DogfoodChange, approver: str) -> DogfoodChange:
    """L'approvazione finale arriva da un'identita' diversa dall'autore."""
    if change.stage is not ChangeStage.MEASURED:
        raise ContractValidationError("only a measured change can be approved")
    if not approver.strip():
        raise ContractValidationError("an approval needs an approver")
    if approver.lower() == change.author.lower():
        raise ContractValidationError("the approver must differ from the author")
    return replace(change, stage=ChangeStage.APPROVED, approver=approver, revision=change.revision + 1)


def regressed(change: DogfoodChange, thresholds: dict) -> bool:
    """Una variante e' una regressione se viola una soglia sul valore misurato."""
    for metric, target in thresholds.items():
        variant = change.variant_metrics.get(metric)
        if variant is None or variant >= target:
            return True
    return False
