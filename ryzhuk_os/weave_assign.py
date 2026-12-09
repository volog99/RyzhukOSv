"""Assegnazione degli agenti: manuale, automatica o mista (SPEC Weave 002 §9).

Funzioni pure, senza rete. Le scelte esplicite del proprietario prevalgono sul
ranking; i vincoli duri (privacy, cloud, tool, budget) valgono per tutti e non
si leggono mai da testi liberi: solo da campi tipizzati.
Idea dalla formula di §9.1, coefficienti da calibrare con prove reali.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Callable, Iterable, Mapping

MANUAL = "manual"
AUTOMATIC = "auto"
MIXED = "mixed"
MODES = (MANUAL, AUTOMATIC, MIXED)
BY_OWNER = "owner"
BY_ORCHESTRATOR = "orchestrator"


class AssignError(ValueError):
    """Assegnazione impossibile o non permessa (messaggio in italiano)."""


@dataclass(frozen=True)
class AgentProfile:
    agent_id: str
    roles: tuple[str, ...]
    success_rate: float = 0.5  # 0..1, da calibrare
    token_cost: float = 0.0  # euro per milione di token
    compute_cost: float = 0.0  # euro per compito
    load: float = 0.0  # 0..1
    tools: tuple[str, ...] = ()
    private_data_ok: bool = False
    cloud: bool = False


@dataclass(frozen=True)
class TaskSpec:
    task_id: str
    role: str
    value: float = 1.0
    tokens: int = 10_000
    tools: tuple[str, ...] = ()
    private_data: bool = False
    risk: float = 0.0  # 0..1


@dataclass(frozen=True)
class Constraints:
    forbid_cloud: bool = False
    budget_eur: float | None = None
    stop_when_exhausted: bool = True
    approval_required: tuple[str, ...] = ()  # azioni da approvare, es. "publish_production"
    coordination_penalty: float = 0.05  # per ogni agente in piu'
    risk_weight: float = 1.0


@dataclass(frozen=True)
class Assignment:
    task_id: str
    agent_id: str
    selected_by: str


@dataclass(frozen=True)
class Plan:
    mode: str
    assignments: tuple[Assignment, ...]
    cost_eur: float
    blocked: bool = False
    requires_approval: tuple[str, ...] = ()
    notes: tuple[str, ...] = field(default_factory=tuple)

    def agents(self) -> set[str]:
        return {item.agent_id for item in self.assignments}


def _allowed(agent: AgentProfile, task: TaskSpec, rules: Constraints) -> str:
    """Motivo per cui l'agente non puo' fare il compito (vuoto se puo')."""
    if task.role not in agent.roles:
        return "non ha il ruolo richiesto"
    if rules.forbid_cloud and agent.cloud:
        return "il cloud e' vietato dai vincoli"
    if task.private_data and not agent.private_data_ok:
        return "i dati privati non possono andare a questo agente"
    missing = [tool for tool in task.tools if tool not in agent.tools]
    if missing:
        return "mancano gli strumenti: " + ", ".join(missing)
    return ""


def task_cost(agent: AgentProfile, task: TaskSpec) -> float:
    return agent.token_cost * task.tokens / 1_000_000 + agent.compute_cost


def utility(agent: AgentProfile, task: TaskSpec, rules: Constraints) -> float:
    """§9.1: successo atteso * valore - costo token - costo di calcolo - rischio (e carico)."""
    risk = task.risk * rules.risk_weight * (1 - agent.success_rate)
    return agent.success_rate * (1 - agent.load) * task.value - task_cost(agent, task) - risk


def _check(
    agents: Mapping[str, AgentProfile], tasks: Iterable[TaskSpec], mode: str
) -> list[TaskSpec]:
    if mode not in MODES:
        raise AssignError("modalita' sconosciuta: manual, auto o mixed")
    listed = list(tasks)
    if len({t.task_id for t in listed}) != len(listed):
        raise AssignError("ci sono compiti con lo stesso identificativo")
    return listed


def assign(
    mode: str,
    tasks: Iterable[TaskSpec],
    agents: Iterable[AgentProfile],
    rules: Constraints | None = None,
    explicit: Mapping[str, str] | None = None,
) -> Plan:
    """Assegna i compiti. `explicit` mappa compito -> agente scelto dal proprietario."""
    rules = rules or Constraints()
    pool = {a.agent_id: a for a in agents}
    todo = _check(pool, tasks, mode)
    explicit = dict(explicit or {})
    if mode == AUTOMATIC and explicit:
        raise AssignError("in modalita' automatica non ci sono scelte esplicite")
    by_id = {t.task_id: t for t in todo}
    if set(explicit) - set(by_id):
        raise AssignError("scelta esplicita per un compito che non esiste")
    if mode == MANUAL and set(by_id) - set(explicit):
        raise AssignError("in modalita' manuale ogni compito ha un agente scelto")
    chosen: dict[str, Assignment] = {}
    for task_id, agent_id in explicit.items():
        agent = pool.get(agent_id)
        if agent is None:
            raise AssignError("l'agente scelto non esiste")
        reason = _allowed(agent, by_id[task_id], rules)
        if reason:  # il kernel blocca solo cio' che non e' autorizzato (§9)
            raise AssignError(f"{agent_id} non puo' fare {task_id}: {reason}")
        chosen[task_id] = Assignment(task_id, agent_id, BY_OWNER)
    rest = [t for t in todo if t.task_id not in chosen]
    notes: list[str] = []
    if rest:
        for item in _auto(rest, pool, rules, notes, set(a.agent_id for a in chosen.values())):
            chosen[item.task_id] = item
    ordered = tuple(chosen[t.task_id] for t in todo)
    cost = sum(task_cost(pool[i.agent_id], by_id[i.task_id]) for i in ordered)
    blocked = rules.budget_eur is not None and cost > rules.budget_eur and rules.stop_when_exhausted
    if blocked:
        notes.append("il costo stimato supera il budget: ci si ferma")
    return Plan(
        mode, ordered, round(cost, 6), blocked, tuple(rules.approval_required), tuple(notes)
    )


def _auto(
    tasks: list[TaskSpec],
    pool: Mapping[str, AgentProfile],
    rules: Constraints,
    notes: list[str],
    already: set[str],
) -> list[Assignment]:
    options: dict[str, list[tuple[float, str]]] = {}
    for task in tasks:
        ranked = sorted(
            (
                (utility(a, task, rules), a.agent_id)
                for a in pool.values()
                if not _allowed(a, task, rules)
            ),
            key=lambda pair: (-pair[0], pair[1]),
        )
        if not ranked:
            raise AssignError(f"nessun agente puo' fare {task.task_id}")
        options[task.task_id] = ranked
    spread = {tid: ranked[0][1] for tid, ranked in options.items()}
    spread_agents = set(spread.values()) | already
    spread_score = sum(options[t][0][0] for t in options) - rules.coordination_penalty * (
        len(spread_agents) - 1
    )
    best_single: tuple[float, str] | None = None
    for agent_id in sorted(pool):
        scores = []
        for tid, ranked in options.items():
            found = next((u for u, a in ranked if a == agent_id), None)
            if found is None:
                break
            scores.append(found)
        else:
            total = sum(scores) - rules.coordination_penalty * len(already - {agent_id})
            if best_single is None or total > best_single[0]:
                best_single = (total, agent_id)
    # prima un solo agente: si aumenta solo se il vantaggio supera il coordinamento
    if best_single is not None and best_single[0] >= spread_score:
        notes.append("un solo agente: la parallelizzazione non conviene")
        return [Assignment(tid, best_single[1], BY_ORCHESTRATOR) for tid in options]
    notes.append("piu' agenti: il vantaggio supera il costo di coordinamento")
    return [Assignment(tid, agent_id, BY_ORCHESTRATOR) for tid, agent_id in spread.items()]


def replace_agent(
    plan: Plan,
    task_id: str,
    new_agent_id: str,
    *,
    agents: Iterable[AgentProfile],
    tasks: Iterable[TaskSpec],
    rules: Constraints | None = None,
    authorize: Callable[[str, str, str], bool] | None = None,
) -> Plan:
    """Sostituisce un agente, ricontrollando pool e vincoli come all'assegnazione (§16.5).

    Se l'agente lo ha scelto il proprietario serve `authorize(compito, vecchio, nuovo)`,
    cioe' una verifica esterna (il Gate): non basta che il chiamante dichiari l'ok.
    """
    rules = rules or Constraints()
    pool = {a.agent_id: a for a in agents}
    by_id = {t.task_id: t for t in tasks}
    item = next((a for a in plan.assignments if a.task_id == task_id), None)
    if item is None or task_id not in by_id:
        raise AssignError("compito sconosciuto")
    agent = pool.get(new_agent_id)
    if agent is None:
        raise AssignError("l'agente scelto non esiste")
    for other in plan.assignments:  # il piano deve restare calcolabile per intero
        if other.agent_id not in pool:
            raise AssignError(f"{other.agent_id} non e' piu' nel gruppo degli agenti")
        if other.task_id not in by_id:
            raise AssignError(f"manca la descrizione del compito {other.task_id}")
    reason = _allowed(agent, by_id[task_id], rules)
    if reason:
        raise AssignError(f"{new_agent_id} non puo' fare {task_id}: {reason}")
    if item.selected_by == BY_OWNER and (
        authorize is None or authorize(task_id, item.agent_id, new_agent_id) is not True
    ):
        raise AssignError("l'agente lo ha scelto il proprietario: serve la sua autorizzazione")
    items = tuple(
        replace(a, agent_id=new_agent_id) if a.task_id == task_id else a for a in plan.assignments
    )
    cost = sum(task_cost(pool[a.agent_id], by_id[a.task_id]) for a in items)
    over = rules.budget_eur is not None and cost > rules.budget_eur and rules.stop_when_exhausted
    return replace(plan, assignments=items, cost_eur=round(cost, 6), blocked=bool(over))
