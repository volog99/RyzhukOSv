"""S20: la ripresa non rifà una chiamata a pagamento già fatta (spec §8, criterio 9).

Prima legge il checkpoint e il registro costi; due passi senza progresso fermano
l'agente; il modello nuovo riceve il brief di continuità; per Claude Code l'id di
sessione arriva al parametro ``resume`` del driver. Solo dati finti, niente rete.
"""

from __future__ import annotations

import json
import threading
from decimal import Decimal
from types import SimpleNamespace

import pytest

from ryzhuk_os.contracts.costs import CostLedgerEntry
from ryzhuk_os.cost_governor import record_unconfirmed
from ryzhuk_os.durable_execution import resume_decision
from ryzhuk_os.governed_runtime import GovernedAgentRuntime
from ryzhuk_os.long_running_runtime import (
    CheckpointKind,
    LongRunningRuntime,
    ResumePacket,
    agent_with_resume,
    claude_resume_id,
)
from ryzhuk_os.no_progress_guard import NoProgressGuard
from ryzhuk_os.recovery_controller import RecoveryController, cycle_progress_state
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


def _packet(session_id):
    return ResumePacket.from_dict(
        {"mission_id": "m", "work_order_id": "wo", "external_session_id": session_id}
    )


def test_id_di_sessione_dal_pacchetto_confermato_dal_registro(tmp_path):
    """L'id viene dal checkpoint dell'incarico; il registro di Claude Code lo conferma soltanto."""
    log = _jsonl(
        tmp_path / "sessione.jsonl",
        [
            {"type": "user", "sessionId": "sess-mia-1", "message": {"content": "segreto"}},
            {"type": "assistant", "sessionId": "sess-altro-compito"},
        ],
    )
    # L'ultima sessione del registro e' di un altro compito: non si riprende quella.
    assert claude_resume_id(_packet("sess-mia-1"), log) == "sess-mia-1"
    assert claude_resume_id(_packet("sess-mai-vista"), log) == ""
    assert claude_resume_id(_packet("sess-mia-1")) == "sess-mia-1"
    assert claude_resume_id(_packet("sess-mia-1"), tmp_path / "manca.jsonl") == ""
    assert claude_resume_id(None, log) == ""
    assert claude_resume_id(_packet(""), log) == ""
    assert claude_resume_id(_packet("id\n")) == ""


def test_id_di_sessione_salvato_col_checkpoint_solo_se_in_forma():
    runtime = LongRunningRuntime()
    common = dict(mission_id="m", objective="o", state="in_progress", kind=CheckpointKind.HANDOFF)
    runtime.save(work_order_id="wo", sequence=1, external_session_id="id\n", **common)
    assert runtime.store.resume("m", "wo").external_session_id == ""
    runtime.save(work_order_id="wo", sequence=2, external_session_id="sess-1", **common)
    assert runtime.store.resume("m", "wo").external_session_id == "sess-1"


def test_agente_ripreso_dal_checkpoint_dell_incarico(tmp_path):
    runtime = LongRunningRuntime()
    common = dict(mission_id="m", objective="o", state="in_progress", kind=CheckpointKind.HANDOFF)
    runtime.save(work_order_id="wo", sequence=1, external_session_id="sess-mia-1", **common)
    log = _jsonl(tmp_path / "s.jsonl", [{"type": "assistant", "sessionId": "sess-mia-1"}])
    agent = {"id": "claude", "params": {"external": {}}}
    resumed = runtime.resume_agent("m", "wo", agent, log_path=log)
    assert resumed["params"]["external"]["resume"] == "sess-mia-1"
    assert runtime.resume_agent("m", "mai-visto", agent, log_path=log) == agent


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
    agent = agent_with_resume(
        _agente(banco["progetto"]), claude_resume_id(_packet("sess-finta-2"), log)
    )
    _corri(banco, "lavora", agent)
    argv = _visto(banco)["argv"]
    assert argv[argv.index("--resume") + 1] == "sess-finta-2"


# -- correzioni della revisione (#81) -----------------------------------------


def _parent_and_plan(runtime, adapter, parent_ref):
    parent = _order(runtime)
    parent_ref["id"] = parent.id
    cycle = runtime.execute(parent.id, adapter)
    return parent, cycle, runtime.plan_recovery(parent.id, cycle)


def test_due_thread_creano_un_solo_figlio(base):
    calls: list = []
    parent_ref: dict = {}
    adapter = CountingAdapter(calls, parent_ref)
    store = Store(base)
    try:
        runtime = _runtime(store)
        parent, cycle, plan = _parent_and_plan(runtime, adapter, parent_ref)
        barrier = threading.Barrier(2)
        made: list = []

        def crea():
            barrier.wait()
            made.append(runtime.create_continuation_work_order(parent.id, cycle, plan).id)

        threads = [threading.Thread(target=crea) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        assert len(made) == 2 and len(set(made)) == 1
        children = [o for o in runtime.work_orders.list(project_id="p") if o.parent_id]
        assert [o.id for o in children] == made[:1]
    finally:
        store.close()


def test_due_riprese_in_parallelo_pagano_una_volta(base):
    calls: list = []
    parent_ref: dict = {}
    adapter = CountingAdapter(calls, parent_ref)
    store = Store(base)
    try:
        runtime = _runtime(store)
        parent, cycle, _plan = _parent_and_plan(runtime, adapter, parent_ref)
        barrier = threading.Barrier(2)
        outcomes: list = []

        def riprendi():
            barrier.wait()
            outcomes.append(runtime.recover(parent.id, cycle, lambda *_: adapter).status)

        threads = [threading.Thread(target=riprendi) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        children = [o for o in runtime.work_orders.list(project_id="p") if o.parent_id]
        assert len(children) == 1
        assert calls.count(children[0].id) == 1, calls
        assert len(outcomes) == 2 and set(outcomes) <= {"completed", "verify"}
    finally:
        store.close()


def test_figlio_riaperto_dopo_esito_non_confermato_si_riesegue(base):
    calls: list = []
    parent_ref: dict = {}
    adapter = CountingAdapter(calls, parent_ref)
    store = Store(base)
    try:
        runtime = _runtime(store)
        parent, cycle, plan = _parent_and_plan(runtime, adapter, parent_ref)
        child = runtime.create_continuation_work_order(parent.id, cycle, plan)
        runtime.work_orders.start(child.id)
        runtime.durable.checkpoint(child.id, "execution_running", {})
        blocked = runtime.recover(parent.id, cycle, lambda *_: adapter)
        assert blocked.status == "verify"
        assert child.id in blocked.reason
        assert "riprova dopo esito non confermato" in blocked.reason
        _decision, position = resume_decision(store.workflow_store, child.id)
        runtime.retry_unconfirmed(
            child.id, expected_position=position, operator_id="capo", reason="controllato"
        )
        assert runtime.paid_continuation(parent.id) == (runtime.work_orders.get(child.id), "fresh")
        again = runtime.recover(parent.id, cycle, lambda *_: adapter)
        assert again.status == "completed"
        assert calls.count(child.id) == 1
    finally:
        store.close()


def test_figlio_concluso_prevale_su_uno_da_verificare(base):
    calls: list = []
    parent_ref: dict = {}
    adapter = CountingAdapter(calls, parent_ref)
    store = Store(base)
    try:
        runtime = _runtime(store)
        parent, cycle, plan = _parent_and_plan(runtime, adapter, parent_ref)
        done = runtime.create_continuation_work_order(parent.id, cycle, plan)
        runtime.execute(done.id, adapter)
        stale = runtime.work_orders.create(
            project_id="p",
            title="Continuation: Guida",
            objective="vecchio tentativo",
            parent_id=parent.id,
            assigned_agent="review",
        )
        runtime.work_orders.start(stale.id)
        runtime.durable.checkpoint(stale.id, "execution_running", {})
        child, decision = runtime.paid_continuation(parent.id)
        assert (child.id, decision) == (done.id, "done")
    finally:
        store.close()


def test_snapshot_della_guardia_salvato_col_checkpoint():
    first = LongRunningRuntime()
    common = dict(mission_id="m", work_order_id="wo", objective="o", state="in_progress")
    for sequence in (1, 2, 3):
        first.save(sequence=sequence, kind=CheckpointKind.HANDOFF, completed=("a",), **common)
    last = first.store.latest("m", "wo")
    assert last.progress_streak == 2 and last.progress_digest
    # Riavvio con la sola ultima istantanea: il conto non riparte da zero.
    after = LongRunningRuntime()
    after.store.append(last)
    assert after.progress("m", "wo").should_stop


def test_guardia_inoltrata_dal_runtime_e_snapshot_nell_esito(base):
    calls: list = []
    parent_ref: dict = {}
    adapter = CountingAdapter(calls, parent_ref)
    store = Store(base)
    try:
        runtime = _runtime(store)
        parent, cycle, _plan = _parent_and_plan(runtime, adapter, parent_ref)
        guard = NoProgressGuard(max_unchanged=1)
        guard.observe(cycle_progress_state(cycle))
        saved = guard.snapshot()
        out = runtime.recover(
            parent.id,
            cycle,
            lambda *_: adapter,
            progress_guard=NoProgressGuard.restore(saved, max_unchanged=1),
        )
        assert out.status == "no_progress"
        assert out.progress["streak"] == 1
        assert calls == [parent.id]
        fresh = runtime.execute_with_recovery(
            parent.id,
            lambda *_: adapter,
            progress_guard=NoProgressGuard.restore(saved, max_unchanged=1),
        )
        assert fresh.status == "no_progress"
    finally:
        store.close()


def test_registro_illeggibile_non_ferma_il_checkpoint():
    class Rotto:
        def spent_on_task(self, _task):
            raise OSError("disco")

    runtime = LongRunningRuntime(ledger=Rotto())
    saved = runtime.save(
        mission_id="m",
        work_order_id="wo",
        sequence=1,
        kind=CheckpointKind.HANDOFF,
        objective="o",
        state="s",
    )
    assert saved.spent_usd == 0.0
    assert runtime.spent_on("wo") == 0.0
