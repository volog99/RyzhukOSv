"""Il piano del Governor: decomposizione, dipendenze, budget e quality gate.

Quando un obiettivo e' troppo grande per un solo WorkOrder, il Governor lo
*scompone* in un piano di passi: ogni passo ha un ufficio, un ruolo, le
dipendenze (un passo parte solo quando i precedenti sono fatti) e i criteri di
accettazione che fanno da quality gate. Avanzare un passo e' idempotente:
ripetere lo stesso stato non cambia nulla.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from ryzhuk_os.contracts.common import ContractValidationError, require_text
from ryzhuk_os.contracts.work_order import Budget

STATUSES = ("pending", "running", "done", "failed")


@dataclass(frozen=True)
class PlanStep:
    id: str
    objective: str
    office: str = ""
    responsible_role: str = ""
    dependencies: tuple[str, ...] = ()
    budget: Budget = field(default_factory=Budget)
    acceptance: tuple[str, ...] = ()
    status: str = "pending"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("objective", self.objective)
        if self.status not in STATUSES:
            raise ContractValidationError("unknown step status: " + self.status)


@dataclass(frozen=True)
class MissionPlan:
    objective: str
    steps: tuple[PlanStep, ...] = ()

    def __post_init__(self) -> None:
        require_text("objective", self.objective)
        validate_plan(self)


def validate_plan(plan: MissionPlan) -> None:
    """Un piano e' un DAG: id unici, dipendenze che esistono, nessun ciclo."""
    ids = {step.id for step in plan.steps}
    if len(ids) != len(plan.steps):
        raise ContractValidationError("step ids must be unique")
    for step in plan.steps:
        for dep in step.dependencies:
            if dep not in ids:
                raise ContractValidationError("unknown dependency: " + dep)
            if dep == step.id:
                raise ContractValidationError("a step cannot depend on itself: " + dep)
    if _has_cycle(plan.steps):
        raise ContractValidationError("the plan has a dependency cycle")


def _has_cycle(steps: tuple[PlanStep, ...]) -> bool:
    """Una DFS con tre colori: grigio = in visita (arco all'indietro = ciclo)."""
    color: dict[str, int] = {step.id: 0 for step in steps}  # 0 bianco, 1 grigio, 2 nero
    for step in steps:
        if _visit(step.id, steps, color):
            return True
    return False


def _visit(node: str, steps: tuple[PlanStep, ...], color: dict[str, int]) -> bool:
    if color[node] == 1:
        return True
    if color[node] == 2:
        return False
    color[node] = 1
    step = next(s for s in steps if s.id == node)
    for dep in step.dependencies:
        if _visit(dep, steps, color):
            return True
    color[node] = 2
    return False


def quality_gate(step: PlanStep, evidence: tuple[str, ...]) -> bool:
    """Un passo supera il gate se ogni criterio di accettazione ha un'evidenza."""
    if not step.acceptance:
        return True
    return all(criterion in evidence for criterion in step.acceptance)


def ready_steps(plan: MissionPlan) -> tuple[PlanStep, ...]:
    """I passi pronti: dipendenze tutte `done` e stato ancora pending."""
    done = {step.id for step in plan.steps if step.status == "done"}
    return tuple(
        step
        for step in plan.steps
        if step.status == "pending" and set(step.dependencies) <= done
    )


def advance(plan: MissionPlan, step_id: str, status: str) -> MissionPlan:
    """Avanza un passo allo stato richiesto. Idempotente: stesso stato, nessun cambio."""
    if status not in STATUSES:
        raise ContractValidationError("unknown step status: " + status)
    steps = []
    found = False
    for step in plan.steps:
        if step.id == step_id:
            found = True
            if step.status != status:
                step = replace(step, status=status)
        steps.append(step)
    if not found:
        raise KeyError(step_id)
    return replace(plan, steps=tuple(steps))
