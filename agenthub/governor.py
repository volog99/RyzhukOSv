"""Il Governor: il supervisore centrale che pianifica e controlla.

Non e' un agente onnipotente e non e' un quinto ufficio: e' una funzione
trasversale della Direzione. Decide se una proposta di miglioramento puo'
procedere da sola, se serve un'approvazione umana, se autore e verifier sono
identita' distinte e se il budget concesso basta.

Il ciclo segue la sezione 8.1 della specifica, le classi di autonomia la 8.2.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from agenthub.contracts.common import ContractValidationError
from agenthub.contracts.improvement import AutonomyClass, ImprovementProposal
from agenthub.contracts.work_order import Budget


class ImprovementStage(str, Enum):
    DETECTED = "detected"
    DIAGNOSED = "diagnosed"
    RESEARCHING = "researching"
    PROPOSED = "proposed"
    SANDBOXED = "sandboxed"
    EVALUATED = "evaluated"
    INDEPENDENTLY_VERIFIED = "independently_verified"
    APPROVED = "approved"
    CANARY = "canary"
    PROMOTED = "promoted"
    OBSERVED = "observed"
    CONFIRMED = "confirmed"
    ROLLED_BACK = "rolled_back"


CYCLE = (
    ImprovementStage.DETECTED,
    ImprovementStage.DIAGNOSED,
    ImprovementStage.RESEARCHING,
    ImprovementStage.PROPOSED,
    ImprovementStage.SANDBOXED,
    ImprovementStage.EVALUATED,
    ImprovementStage.INDEPENDENTLY_VERIFIED,
    ImprovementStage.APPROVED,
    ImprovementStage.CANARY,
    ImprovementStage.PROMOTED,
    ImprovementStage.OBSERVED,
    ImprovementStage.CONFIRMED,
)

ROLLBACK_FROM = (ImprovementStage.CANARY, ImprovementStage.OBSERVED)
APPROVAL_REQUIRED = (AutonomyClass.CONTROLLED_CHANGE, AutonomyClass.CRITICAL_ACTION)
REVIEWED_FROM = (
    AutonomyClass.REVERSIBLE_EXPERIMENT,
    AutonomyClass.CONTROLLED_CHANGE,
    AutonomyClass.CRITICAL_ACTION,
)


def advance(current: ImprovementStage) -> ImprovementStage:
    """Lo stadio successivo del ciclo di miglioramento."""
    if current in (ImprovementStage.CONFIRMED, ImprovementStage.ROLLED_BACK):
        raise ContractValidationError("the cycle is already closed: " + current.value)
    return CYCLE[CYCLE.index(current) + 1]


def can_rollback(stage: ImprovementStage) -> bool:
    """Si torna indietro solo da canary o da observed."""
    return stage in ROLLBACK_FROM


def requires_human_approval(autonomy_class: AutonomyClass) -> bool:
    """G3 e G4 richiedono sempre un'approvazione umana esplicita."""
    return autonomy_class in APPROVAL_REQUIRED


def requires_independent_review(autonomy_class: AutonomyClass) -> bool:
    """Da G2 in su serve un verifier che non sia l'autore."""
    return autonomy_class in REVIEWED_FROM


def assert_distinct_roles(author: str, verifier: str) -> None:
    """Autore, verifier e release authority restano identita' distinte."""
    left = (author or "").strip().lower()
    right = (verifier or "").strip().lower()
    if not left or not right or left == right:
        raise ContractValidationError("author and verifier must be different identities")


def within_budget(
    budget: Budget, spent_usd: Decimal = Decimal("0"), tokens_used: int = 0, tool_calls: int = 0
) -> bool:
    """Il budget concesso basta? Zero vuol dire nessun tetto."""
    if budget.max_usd > 0 and Decimal(str(spent_usd or 0)) > budget.max_usd:
        return False
    if budget.max_tokens > 0 and int(tokens_used or 0) > budget.max_tokens:
        return False
    if budget.max_tool_calls > 0 and int(tool_calls or 0) > budget.max_tool_calls:
        return False
    return True


@dataclass(frozen=True)
class GovernorDecision:
    proposal_id: str
    stage: ImprovementStage
    auto_authorized: bool
    reason: str
    required_approvals: tuple[str, ...]


class Governor:
    """Il supervisore: registra le proposte e decide cosa puo' procedere."""

    def __init__(self, repository, project_id: str = "local") -> None:
        self.repository = repository
        self.project_id = project_id

    def propose(self, proposal: ImprovementProposal) -> GovernorDecision:
        self.repository.save(proposal)
        auto = not requires_human_approval(proposal.autonomy_class)
        if auto:
            reason = "within approved autonomy: " + proposal.autonomy_class.value
            approvals: tuple[str, ...] = ()
        else:
            reason = "autonomy class " + proposal.autonomy_class.value + " requires approval"
            approvals = ("human-approval",)
        return GovernorDecision(
            proposal_id=proposal.id,
            stage=ImprovementStage.PROPOSED,
            auto_authorized=auto,
            reason=reason,
            required_approvals=approvals,
        )
