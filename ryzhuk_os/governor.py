"""Il Governor: il supervisore centrale che pianifica e controlla.

Non e' un agente onnipotente e non e' un quinto ufficio: e' una funzione
trasversale della Direzione. Decide se una proposta di miglioramento puo'
procedere da sola, se serve un'approvazione umana, se autore e verifier sono
identita' distinte e se il budget concesso basta.

Il ciclo segue la sezione 8.1 della specifica, le classi di autonomia la 8.2.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from enum import Enum

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.graph import KnowledgeEdge, KnowledgeNode
from ryzhuk_os.contracts.improvement import AutonomyClass, ImprovementProposal
from ryzhuk_os.contracts.research import TrustLevel
from ryzhuk_os.contracts.work_order import Budget, Office, RiskLevel, WorkOrder
from ryzhuk_os.intake import intake_from_request
from ryzhuk_os.knowledge_graph import KnowledgeGraph
from ryzhuk_os.offices import profile_for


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
RISK_BY_AUTONOMY = {
    AutonomyClass.OBSERVATION: RiskLevel.LOW,
    AutonomyClass.SAFE_OPTIMIZATION: RiskLevel.LOW,
    AutonomyClass.REVERSIBLE_EXPERIMENT: RiskLevel.MEDIUM,
    AutonomyClass.CONTROLLED_CHANGE: RiskLevel.HIGH,
    AutonomyClass.CRITICAL_ACTION: RiskLevel.CRITICAL,
}


def risk_for(autonomy_class: AutonomyClass) -> RiskLevel:
    return RISK_BY_AUTONOMY.get(autonomy_class, RiskLevel.HIGH)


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
        raise ContractValidationError(
            "author and verifier must be different identities"
        )


def within_budget(
    budget: Budget,
    spent_usd: Decimal = Decimal("0"),
    tokens_used: int = 0,
    tool_calls: int = 0,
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

    def __init__(
        self,
        repository,
        project_id: str = "local",
        knowledge_graph: KnowledgeGraph | None = None,
    ) -> None:
        self.repository = repository
        self.project_id = project_id
        self.knowledge_graph = knowledge_graph

    def propose(self, proposal: ImprovementProposal) -> GovernorDecision:
        prior = self._existing_proposal(proposal)
        if prior is not None:
            raise ContractValidationError(
                "a proposal for this objective already exists: " + prior.id
            )
        self.repository.save(proposal)
        self._record_proposal(proposal)
        auto = not requires_human_approval(proposal.autonomy_class)
        if auto:
            reason = "within approved autonomy: " + proposal.autonomy_class.value
            approvals: tuple[str, ...] = ()
        else:
            reason = (
                "autonomy class " + proposal.autonomy_class.value + " requires approval"
            )
            approvals = ("human-approval",)
        return GovernorDecision(
            proposal_id=proposal.id,
            stage=ImprovementStage.PROPOSED,
            auto_authorized=auto,
            reason=reason,
            required_approvals=approvals,
        )

    def _existing_proposal(
        self, proposal: ImprovementProposal
    ) -> ImprovementProposal | None:
        """I tentativi gia' fatti vengono ricordati: stessa objective = stessa proposta."""
        lister = getattr(self.repository, "list", None)
        if lister is None:
            return None
        for item in lister("improvement-proposal"):
            if (
                getattr(item, "objective", "") == proposal.objective
                and item.id != proposal.id
            ):
                return item
        return None

    def _record_proposal(self, proposal: ImprovementProposal) -> None:
        """Il System Observer annota la proposta nel System Knowledge Graph."""
        if self.knowledge_graph is None:
            return
        self.knowledge_graph.upsert_node(
            KnowledgeNode(
                id="proposal/" + proposal.id,
                kind="improvement-proposal",
                label=proposal.objective,
                provenance="governor",
                trust_level=TrustLevel.PRIMARY_SOURCE,
                valid_from=proposal.created_at,
                payload={
                    "autonomyClass": proposal.autonomy_class.value,
                    "risk": proposal.risk,
                    "affectedComponents": list(proposal.affected_components),
                },
            )
        )

    def plan(
        self, proposal: ImprovementProposal, owning_office: Office = Office.WEB
    ) -> WorkOrder:
        intake = intake_from_request(
            {
                "id": "wo-" + proposal.id,
                "objective": proposal.objective,
                "constraints": proposal.affected_components,
                "acceptanceCriteria": proposal.success_thresholds,
                "requiredEvidence": proposal.evidence,
                "riskLevel": risk_for(proposal.autonomy_class).value,
            },
            project_id=proposal.project_id,
        )
        order = intake.work_order
        planned = replace(
            order,
            owning_office=owning_office,
            responsible_role=profile_for(owning_office).lead,
            dependencies=(proposal.id,),
            inputs={
                **order.inputs,
                "proposalId": proposal.id,
                "autonomyClass": proposal.autonomy_class.value,
                "proposedBy": "Improvement Architect",
            },
        )
        self._record_work_order(proposal, planned)
        return planned

    def _record_work_order(
        self, proposal: ImprovementProposal, order: WorkOrder
    ) -> None:
        """La proposta genera un Work Order: il grafo collega causa ed effetto."""
        if self.knowledge_graph is None:
            return
        self.knowledge_graph.upsert_node(
            KnowledgeNode(
                id="work-order/" + order.id,
                kind="work-order",
                label=order.objective,
                provenance="governor",
                trust_level=TrustLevel.PRIMARY_SOURCE,
                valid_from=order.created_at,
                payload={
                    "office": order.owning_office.value,
                    "risk": order.risk_level.value,
                },
            )
        )
        self.knowledge_graph.link(
            KnowledgeEdge(
                id="edge/" + proposal.id + "/" + order.id,
                source="proposal/" + proposal.id,
                target="work-order/" + order.id,
                relation="planned_by",
                provenance="governor",
            )
        )
