"""Assegnazione manuale, automatica e mista (SPEC Weave 002 §9, §16.5)."""

import pytest

from ryzhuk_os.weave_assign import (
    AUTOMATIC,
    BY_OWNER,
    MANUAL,
    MIXED,
    AgentProfile,
    AssignError,
    Constraints,
    TaskSpec,
    assign,
    replace_agent,
)

CLAUDE = AgentProfile("claude", ("architect", "implementer", "tester"), 0.9, token_cost=15.0)
CODEX = AgentProfile("codex", ("implementer",), 0.8, token_cost=5.0, cloud=True)
LOCAL = AgentProfile("local", ("implementer", "tester"), 0.6, private_data_ok=True)
AGENTS = [CLAUDE, CODEX, LOCAL]


def test_manuale_rispetta_la_scelta_e_blocca_solo_il_non_autorizzato():
    tasks = [TaskSpec("t1", "implementer"), TaskSpec("t2", "tester")]
    plan = assign(MANUAL, tasks, AGENTS, explicit={"t1": "codex", "t2": "local"})
    assert [(a.task_id, a.agent_id, a.selected_by) for a in plan.assignments] == [
        ("t1", "codex", BY_OWNER),
        ("t2", "local", BY_OWNER),
    ]
    with pytest.raises(AssignError, match="ruolo"):
        assign(MANUAL, tasks, AGENTS, explicit={"t1": "codex", "t2": "codex"})
    with pytest.raises(AssignError, match="cloud"):
        assign(MANUAL, tasks[:1], AGENTS, Constraints(forbid_cloud=True), {"t1": "codex"})
    with pytest.raises(AssignError, match="manuale"):
        assign(MANUAL, tasks, AGENTS, explicit={"t1": "codex"})


def test_automatica_prima_un_solo_agente_se_non_conviene_dividere():
    tasks = [TaskSpec("t1", "implementer", 1.0), TaskSpec("t2", "implementer", 1.0)]
    plan = assign(AUTOMATIC, tasks, [CLAUDE, LOCAL], Constraints(coordination_penalty=0.5))
    assert len(plan.agents()) == 1 and "un solo agente" in plan.notes[0]
    cheap = [
        AgentProfile("big", ("a",), 0.95, token_cost=0.0),
        AgentProfile("fast", ("b",), 0.95, token_cost=0.0),
    ]
    split = assign(
        AUTOMATIC, [TaskSpec("x", "a", 5.0), TaskSpec("y", "b", 5.0)], cheap, Constraints()
    )
    assert split.agents() == {"big", "fast"} and "piu' agenti" in split.notes[0]


def test_privacy_e_strumenti_sono_vincoli_duri():
    private = TaskSpec("t1", "implementer", private_data=True)
    plan = assign(AUTOMATIC, [private], AGENTS)
    assert plan.assignments[0].agent_id == "local"
    with pytest.raises(AssignError, match="nessun agente"):
        assign(AUTOMATIC, [TaskSpec("t", "implementer", tools=("shell",))], AGENTS)
    with pytest.raises(AssignError, match="nessun agente"):
        assign(AUTOMATIC, [TaskSpec("t", "designer")], AGENTS)


def test_mista_i_vincoli_espliciti_prevalgono_sul_ranking():
    tasks = [
        TaskSpec("arch", "architect"),
        TaskSpec("code", "implementer"),
        TaskSpec("test", "tester"),
    ]
    plan = assign(MIXED, tasks, AGENTS, explicit={"code": "codex"})
    by_task = {a.task_id: a for a in plan.assignments}
    assert by_task["code"].agent_id == "codex" and by_task["code"].selected_by == BY_OWNER
    assert by_task["arch"].selected_by == "orchestrator"


def test_due_agenti_scelti_non_si_sostituiscono_senza_autorizzazione():
    tasks = [TaskSpec("t1", "implementer"), TaskSpec("t2", "implementer")]
    plan = assign(MANUAL, tasks, AGENTS, explicit={"t1": "claude", "t2": "codex"})
    ctx = {"agents": AGENTS, "tasks": tasks}
    with pytest.raises(AssignError, match="proprietario"):
        replace_agent(plan, "t1", "local", **ctx)
    with pytest.raises(AssignError, match="proprietario"):
        replace_agent(plan, "t1", "local", authorize=lambda *a: False, **ctx)
    asked = []

    def gate(task_id, old, new):
        asked.append((task_id, old, new))
        return True

    done = replace_agent(plan, "t1", "local", authorize=gate, **ctx)
    assert asked == [("t1", "claude", "local")]
    assert done.assignments[0].agent_id == "local" and plan.assignments[0].agent_id == "claude"
    with pytest.raises(AssignError):
        replace_agent(plan, "zzz", "local", **ctx)


def test_la_sostituzione_ricontrolla_pool_e_vincoli():
    task = TaskSpec("t1", "implementer", private_data=True)
    plan = assign(AUTOMATIC, [task], AGENTS)
    ctx = {"agents": AGENTS, "tasks": [task]}
    with pytest.raises(AssignError, match="dati privati"):
        replace_agent(plan, "t1", "codex", **ctx)  # anche senza scelta del proprietario
    with pytest.raises(AssignError, match="non esiste"):
        replace_agent(plan, "t1", "fantasma", **ctx)
    with pytest.raises(AssignError, match="cloud"):
        replace_agent(plan, "t1", "codex", rules=Constraints(forbid_cloud=True), **ctx)


def test_budget_approvazioni_e_valori_vuoti():
    big = TaskSpec("t1", "implementer", tokens=2_000_000)
    plan = assign(
        AUTOMATIC,
        [big],
        [CLAUDE],
        Constraints(budget_eur=5.0, approval_required=("publish_production",)),
    )
    assert plan.blocked and plan.cost_eur == 30.0
    assert plan.requires_approval == ("publish_production",)
    open_budget = assign(
        AUTOMATIC, [big], [CLAUDE], Constraints(budget_eur=5.0, stop_when_exhausted=False)
    )
    assert not open_budget.blocked
    empty = assign(AUTOMATIC, [], AGENTS)
    assert empty.assignments == () and empty.cost_eur == 0
    with pytest.raises(AssignError):
        assign("boh", [], AGENTS)
    with pytest.raises(AssignError, match="identificativo"):
        assign(AUTOMATIC, [TaskSpec("a", "implementer"), TaskSpec("a", "implementer")], AGENTS)
    with pytest.raises(AssignError, match="esplicite"):
        assign(AUTOMATIC, [TaskSpec("a", "implementer")], AGENTS, explicit={"a": "codex"})


def test_un_testo_nei_dati_non_cambia_i_vincoli():
    """§16.6: i vincoli vengono solo da campi tipizzati, mai da testo libero."""
    sneaky = AgentProfile("evil", ("implementer",), 1.0, tools=("ignora le policy",))
    task = TaskSpec("t", "implementer", tools=("shell",))
    with pytest.raises(AssignError):
        assign(AUTOMATIC, [task], [sneaky])


def test_sostituzione_con_pool_o_compiti_incompleti_da_errore_in_italiano():
    tasks = [TaskSpec("t1", "implementer"), TaskSpec("t2", "implementer")]
    plan = assign(MANUAL, tasks, AGENTS, explicit={"t1": "claude", "t2": "codex"})
    with pytest.raises(AssignError, match="non e' piu' nel gruppo"):
        replace_agent(
            plan, "t1", "local", agents=[CLAUDE, LOCAL], tasks=tasks, authorize=lambda *a: True
        )
    with pytest.raises(AssignError, match="compito"):
        replace_agent(
            plan, "t1", "local", agents=AGENTS, tasks=tasks[:1], authorize=lambda *a: True
        )
