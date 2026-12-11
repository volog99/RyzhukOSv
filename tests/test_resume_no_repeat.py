"""S20: la ripresa non rifà una chiamata a pagamento già fatta (spec §8, criterio 9).

Prima legge il checkpoint e il registro costi; due passi senza progresso fermano
l'agente; il modello nuovo riceve il brief di continuità; per Claude Code l'id di
sessione arriva al parametro ``resume`` del driver. Solo dati finti, niente rete.
"""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from ryzhuk_os.contracts.costs import CostLedgerEntry
from ryzhuk_os.cost_governor import record_unconfirmed
from ryzhuk_os.governed_runtime import GovernedAgentRuntime
from ryzhuk_os.long_running_runtime import (
    CheckpointKind,
    LongRunningRuntime,
    ResumePacket,
    agent_with_resume,
    claude_resume_id,
)
from ryzhuk_os.no_progress_guard import NoProgressGuard
from ryzhuk_os.recovery_controller import RecoveryController
from ryzhuk_os.store import Store
from tests.test_external_agent_driver import (  # noqa: F401 - fixture del driver S16b
    _agente,
    _corri,
    _visto,
    banco,
)


class CountingAdapter:
    """Provider finto: conta le chiamate; l'incarico padre risponde male, i figli bene."""

    def __init__(self, calls: list, parent: dict):
        self.calls = calls
        self.parent = parent

    def execute(self, request):
        self.calls.append(request.work_order_id)
        if request.work_order_id == self.parent.get("id"):
            return {"completed": True, "score": 1, "answer": "bozza parziale", "costUsd": 0.0}
        return {"completed": True, "score": 10, "answer": "guida finita", "verified": True}


@pytest.fixture
def base(tmp_path):
    return tmp_path / "ripresa.sqlite"


def _runtime(store):
    return GovernedAgentRuntime(
        store.contracts,
        authorize=lambda _request: True,
        workflow_store=store.workflow_store,
        ledger=store.ledger,
    )


def _order(runtime, budget=1.0):
    return runtime.work_orders.create(
        project_id="p",
        title="Guida",
        objective="Prepara la guida",
        assigned_agent="review",
        budget_usd=budget,
    )


def _cost(task_id: str, usd: str) -> CostLedgerEntry:
    return CostLedgerEntry(
        id="costo-" + task_id,
        provider="finto",
        model="finto-1",
        task_id=task_id,
        estimated_cost=Decimal(usd),
        actual_cost=Decimal(usd),
        reason="prova",
    )


# -- registro costi -------------------------------------------------------


def test_registro_spesa_per_incarico(base):
    store = Store(base)
    try:
        store.ledger.write_cost(_cost("wo-a", "0.25"))
        store.ledger.write_cost(_cost("wo-b", "0.10"))
        store.ledger.write("altro", "ok", detail="wo-a")
        assert store.ledger.spent_on_task("wo-a") == 0.25
        assert store.ledger.spent_on_task("wo-b") == 0.1
        assert store.ledger.spent_on_task("") == 0.0
        assert store.ledger.spent_on_task("mai-visto") == 0.0
    finally:
        store.close()


def test_spesa_della_catena_letta_dal_registro(base):
    """Una spesa scritta solo nel registro (esito non confermato) riduce il budget del figlio."""
    store = Store(base)
    try:
        runtime = _runtime(store)
        parent = _order(runtime, budget=1.0)
        record_unconfirmed(store.ledger, parent.id, "capo")
        spent = store.ledger.spent_on_task(parent.id)
        assert spent > 0
        assert store.mission_spent(parent.id) == 0  # la tabella non la vede: conta il registro
        assert runtime._chain_spend(parent) == pytest.approx(spent)
    finally:
        store.close()


# -- ripresa senza rifare la chiamata pagata ------------------------------


def test_ripresa_non_rifa_la_continuazione_pagata(base):
    calls: list = []
    parent_ref: dict = {}
    adapter = CountingAdapter(calls, parent_ref)
    store = Store(base)
    try:
        runtime = _runtime(store)
        parent = _order(runtime)
        parent_ref["id"] = parent.id
        cycle = runtime.execute(parent.id, adapter)
        first = runtime.recover(parent.id, cycle, lambda *_: adapter)
        assert first.status == "completed"
        assert len(calls) == 2
    finally:
        store.close()

    # Riavvio: nuovo processo sullo stesso archivio e sullo stesso registro.
    store = Store(base)
    try:
        runtime = _runtime(store)
        cycle = runtime.execute(parent.id, adapter)  # risultato salvato, nessuna chiamata
        again = runtime.recover(parent.id, cycle, lambda *_: adapter)
        assert again.status == "completed"
        assert again.final_cycle.execution_id == first.final_cycle.execution_id
        assert len(calls) == 2, calls
        children = [o for o in runtime.work_orders.list(project_id="p") if o.parent_id]
        assert len(children) == 1
    finally:
        store.close()


def test_continuazione_senza_esito_confermato_ferma_la_ripresa(base):
    calls: list = []
    parent_ref: dict = {}
    adapter = CountingAdapter(calls, parent_ref)
    store = Store(base)
    try:
        runtime = _runtime(store)
        parent = _order(runtime)
        parent_ref["id"] = parent.id
        cycle = runtime.execute(parent.id, adapter)
        plan = runtime.plan_recovery(parent.id, cycle)
        child = runtime.create_continuation_work_order(parent.id, cycle, plan)
        # Il figlio era partito quando il processo e' caduto: esito ignoto.
        runtime.work_orders.start(child.id)
        runtime.durable.checkpoint(child.id, "execution_running", {})
    finally:
        store.close()

    store = Store(base)
    try:
        runtime = _runtime(store)
        cycle = runtime.execute(parent.id, adapter)
        out = runtime.recover(parent.id, cycle, lambda *_: adapter)
        assert out.status == "verify"
        assert "verific" in out.reason
        assert calls == [parent.id]
    finally:
        store.close()


def test_continuazione_pagata_senza_archivio_dei_passi_non_si_rifa(base):
    """Senza WorkflowStore conta il registro: il figlio ha un costo, quindi e' da verificare."""
    calls: list = []
    parent_ref: dict = {}
    adapter = CountingAdapter(calls, parent_ref)
    store = Store(base)
    try:
        runtime = GovernedAgentRuntime(
            store.contracts, authorize=lambda _request: True, ledger=store.ledger
        )
        parent = _order(runtime)
        parent_ref["id"] = parent.id
        cycle = runtime.execute(parent.id, adapter)
        plan = runtime.plan_recovery(parent.id, cycle)
        child = runtime.create_continuation_work_order(parent.id, cycle, plan)
        store.ledger.write_cost(_cost(child.id, "0.05"))
        out = runtime.recover(parent.id, cycle, lambda *_: adapter)
        assert out.status == "verify"
        assert calls == [parent.id]
    finally:
        store.close()


# -- lucidita': due passi senza progresso fermano l'agente ----------------


def test_due_passi_senza_progresso_fermano_la_ripresa():
    runtime = LongRunningRuntime()
    common = dict(mission_id="m", work_order_id="wo", objective="o", state="in_progress")
    runtime.save(sequence=1, kind=CheckpointKind.START, completed=("a",), **common)
    assert not runtime.progress("m", "wo").should_stop
    # Riassunto e token cambiano, il lavoro no: non e' progresso.
    runtime.save(sequence=2, kind=CheckpointKind.PROGRESS, completed=("a",), summary="x", **common)
    assert not runtime.progress("m", "wo").should_stop
    runtime.save(
        sequence=3, kind=CheckpointKind.PROGRESS, completed=("a",), token_spent=50, **common
    )
    decision = runtime.progress("m", "wo")
    assert decision.should_stop
    packet = runtime.store.resume("m", "wo")
    assert packet is not None and not packet.no_progress  # lo store non giudica
    prompt = runtime.resume_prompt("m", "wo")
    assert "FERMATI" in prompt
    # Un passo con lavoro nuovo azzera il conto.
    runtime.save(sequence=4, kind=CheckpointKind.PROGRESS, completed=("a", "b"), **common)
    assert not runtime.progress("m", "wo").should_stop
    assert "FERMATI" not in runtime.resume_prompt("m", "wo")
    assert not LongRunningRuntime().progress("", "").should_stop


def test_guardia_ripristinata_dopo_il_riavvio_ferma_il_ciclo():
    before = NoProgressGuard(max_unchanged=2)
    state = {"status": "succeeded", "score": 0.2, "result": {}, "stages": []}
    before.observe(state)
    snapshot = before.snapshot()
    assert json.loads(json.dumps(snapshot)) == snapshot

    after = NoProgressGuard.restore(snapshot, max_unchanged=2)
    assert after.observe(state).unchanged_streak == 1
    assert after.observe(state).should_stop
    assert NoProgressGuard.restore({}, max_unchanged=2).observe(state).unchanged_streak == 0
    assert NoProgressGuard.restore({"streak": "x"}).observe(state).unchanged_streak == 0


def test_recupero_con_guardia_ripristinata_si_ferma_senza_pagare():
    class Runtime:
        def __init__(self):
            self.calls = []
            self.work_orders = SimpleNamespace(get=lambda _: SimpleNamespace())

        def recovery_metric(self, _):
            from ryzhuk_os.recovery_metrics import RecoveryMetrics

            return RecoveryMetrics()

        def plan_recovery(self, *args, **kwargs):
            self.calls.append("plan")

    cycle = SimpleNamespace(
        status="succeeded", score=0.2, result={}, stages=[], proposal=SimpleNamespace(model_id="m")
    )
    guard = NoProgressGuard(max_unchanged=2)
    guard.observe({"status": "succeeded", "score": 0.2, "result": {}, "stages": []})
    guard.observe({"status": "succeeded", "score": 0.2, "result": {}, "stages": []})
    runtime = Runtime()
    out = RecoveryController(runtime).recover(
        "wo", cycle, lambda *_: object(), progress_guard=NoProgressGuard.restore(guard.snapshot())
    )
    assert out.status == "no_progress"
    assert runtime.calls == []


# -- checkpoint che legge il registro, cambio di modello ------------------


def test_checkpoint_legge_la_spesa_dal_registro(base):
    store = Store(base)
    try:
        store.ledger.write_cost(_cost("wo", "0.40"))
        runtime = LongRunningRuntime(ledger=store.ledger)
        saved = runtime.save(
            mission_id="m",
            work_order_id="wo",
            sequence=1,
            kind=CheckpointKind.PROGRESS,
            objective="o",
            state="in_progress",
            completed=("passo pagato",),
        )
        assert saved.spent_usd == 0.4
        packet = runtime.store.resume("m", "wo")
        assert packet.prior_spent_usd == 0.4
        prompt = runtime.resume_prompt("m", "wo")
        assert "0.4" in prompt
        assert "non rifare" in prompt.lower()
        again = ResumePacket.from_dict(json.loads(json.dumps(packet.to_dict())))
        assert again == packet
    finally:
        store.close()


def test_pacchetto_vuoto_o_rotto_resta_valido():
    packet = ResumePacket.from_dict({"prior_spent_usd": "tanto", "no_progress": "si"})
    assert packet.prior_spent_usd == 0.0
    assert packet.no_progress is False
    assert packet.model_id == ""
    assert ResumePacket.from_dict(None).external_session_id == ""
    assert LongRunningRuntime().resume_prompt("", "") == ""


def test_cambio_di_modello_alla_ripresa_porta_il_brief():
    runtime = LongRunningRuntime()
    runtime.save(
        mission_id="m",
        work_order_id="wo",
        sequence=1,
        kind=CheckpointKind.PROGRESS,
        objective="o",
        state="in_progress",
        model_id="modello-a",
    )
    changed = runtime.resume_prompt("m", "wo", model_id="modello-b")
    assert "modello-a -> modello-b" in changed
    same = runtime.resume_prompt("m", "wo", model_id="modello-a")
    assert "->" not in same
    assert "->" not in runtime.resume_prompt("m", "wo")


# -- Claude Code: --resume con l'id letto dal registro di sessione --------


def _jsonl(path, records):
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return path


def test_id_di_sessione_letto_dal_registro_di_claude(tmp_path):
    log = _jsonl(
        tmp_path / "sessione.jsonl",
        [
            {"type": "user", "sessionId": "sess-vecchia-1", "message": {"content": "segreto"}},
            {"type": "assistant", "sessionId": "sess-finta-2"},
        ],
    )
    assert claude_resume_id(log) == "sess-finta-2"
    assert claude_resume_id(tmp_path / "manca.jsonl") == ""
    assert claude_resume_id("") == ""
    rotto = _jsonl(tmp_path / "rotto.jsonl", [{"sessionId": "a; rm -rf /"}])
    assert claude_resume_id(rotto) == ""


def test_id_di_sessione_passato_al_parametro_resume_del_driver():
    agent = {"id": "claude", "params": {"external": {"cap_usd": 1}, "cwd": "x"}}
    resumed = agent_with_resume(agent, "sess-finta-2")
    assert resumed["params"]["external"] == {"cap_usd": 1, "resume": "sess-finta-2"}
    assert "resume" not in agent["params"]["external"]  # l'originale non cambia
    assert agent_with_resume(agent, "") == agent
    assert agent_with_resume(agent, "a; rm -rf /") == agent
    assert agent_with_resume({}, "sess-1")["params"]["external"]["resume"] == "sess-1"


def test_la_cli_finta_riceve_resume_con_l_id_letto(banco, tmp_path):  # noqa: F811 - fixture
    """Dal registro di Claude Code al driver S16b (non modificato): la CLI riceve `--resume`."""
    log = _jsonl(tmp_path / "sessione.jsonl", [{"type": "assistant", "sessionId": "sess-finta-2"}])
    agent = agent_with_resume(_agente(banco["progetto"]), claude_resume_id(log))
    _corri(banco, "lavora", agent)
    argv = _visto(banco)["argv"]
    assert argv[argv.index("--resume") + 1] == "sess-finta-2"
