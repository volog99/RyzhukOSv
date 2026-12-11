"""AS0, criteri 1 e 5: `AgentSession` fa andata e ritorno, passa lo schema, rifiuta gli esempi
non validi; la tabella degli stati della sessione e' provata cella per cella."""

import json
from pathlib import Path

import jsonschema
import pytest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.agent_session import (
    SESSION_TRANSITIONS,
    AgentSession,
    SessionCost,
    SessionState,
)
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.environment import InvalidTransition, check_transition

SCHEMA = json.loads(
    (
        Path(__file__).resolve().parents[2] / "schemas" / "contracts" / "agent-session.schema.json"
    ).read_text(encoding="utf-8")
)


def sessione(**cambi) -> AgentSession:
    dati = dict(
        session_id="ses-1",
        env_id="env-1",
        agent_kind="claude-code",
        agent_id="agente-1",
        transport="acp",
        native_session_id="nat-9",
        terminal_id="term-2",
        state="paused",
        pause_mode="turn",
        priority=2,
        foreground=True,
        started_at="2026-12-11T10:00:00Z",
        last_event_at="2026-12-11T10:10:00Z",
        cost=SessionCost(tokens_in=1200, tokens_out=300, eur=0.42, source="reported"),
        budget_eur=1.5,
        budget_turns=40,
        budget_minutes=90,
        stop_reason="",
    )
    dati.update(cambi)
    return AgentSession(**dati)


def test_andata_e_ritorno_e_schema():
    ses = sessione()
    dati = ses.to_dict()
    jsonschema.validate(dati, SCHEMA)
    assert AgentSession.from_dict(dati) == ses
    assert decode_contract(encode_contract(ses)) == ses
    assert encode_contract(ses)["contractType"] == "agent-session"
    assert dati["cost"] == {"tokensIn": 1200, "tokensOut": 300, "eur": 0.42, "source": "reported"}


def test_minimo_con_valori_vuoti():
    ses = AgentSession(session_id="ses-2", env_id="env-1", agent_kind="internal", agent_id="a")
    dati = ses.to_dict()
    jsonschema.validate(dati, SCHEMA)
    assert ses.state is SessionState.QUEUED
    assert dati["pauseMode"] == "" and dati["cost"]["eur"] == 0
    assert AgentSession.from_dict({**dati, "ignoto": True}) == ses


CHIAVI = {
    "session_id": "sessionId",
    "agent_kind": "agentKind",
    "pause_mode": "pauseMode",
    "budget_eur": "budgetEur",
    "budget_turns": "budgetTurns",
}


@pytest.mark.parametrize(
    "cambi",
    [
        {"session_id": ""},
        {"agent_kind": "aider"},
        {"transport": "ssh"},
        {"state": "dormiente"},
        {"pause_mode": "lungo"},
        {"priority": -1},
        {"budget_eur": -0.01},
        {"budget_turns": -1},
        {"foreground": "si"},
    ],
)
def test_esempi_non_validi_rifiutati_da_classe_e_schema(cambi):
    with pytest.raises(ContractValidationError):
        sessione(**cambi)
    nome, valore = next(iter(cambi.items()))
    dati = sessione().to_dict()
    dati[CHIAVI.get(nome, nome)] = valore
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA)


@pytest.mark.parametrize(
    "cambi",
    [
        {"tokens_in": -1},
        {"eur": -1.0},
        {"source": "indovinato"},
        {"tokens_out": 1.5},
        {"eur": float("inf")},
        {"eur": float("nan")},
    ],
)
def test_costo_non_valido(cambi):
    with pytest.raises(ContractValidationError):
        SessionCost(**cambi)


@pytest.mark.parametrize("valore", [float("inf"), float("-inf"), float("nan")])
def test_tetto_in_euro_finito(valore):
    with pytest.raises(ContractValidationError):
        sessione(budget_eur=valore)


def test_coerenza_tra_campi():
    # una sessione interna parla solo col trasporto interno, e viceversa
    with pytest.raises(ContractValidationError):
        sessione(agent_kind="internal", transport="pty")
    with pytest.raises(ContractValidationError):
        sessione(agent_kind="codex", transport="internal")
    # paused vuole pause_mode=turn, frozen vuole freeze
    with pytest.raises(ContractValidationError):
        sessione(state="paused", pause_mode="")
    with pytest.raises(ContractValidationError):
        sessione(state="frozen", pause_mode="turn")
    assert sessione(state="frozen", pause_mode="freeze").state is SessionState.FROZEN


def test_quota_esaurita_passa_classe_e_schema():
    # R8: lo stato si scrive `quota_esaurita`, come nella spec
    ses = sessione(state="quota_esaurita", pause_mode="", stop_reason="quota del provider")
    assert ses.state is SessionState.QUOTA_EXHAUSTED
    dati = ses.to_dict()
    assert dati["state"] == "quota_esaurita"
    jsonschema.validate(dati, SCHEMA)
    assert AgentSession.from_dict(dati) == ses


def test_quota_esaurita_con_e_senza_ripiego():
    q = SessionState.QUOTA_EXHAUSTED
    # entra anche da una CLI che esce subito per la quota
    check_transition(SESSION_TRANSITIONS, SessionState.STARTING, q)
    # con la coppia di ripiego la vecchia sessione si chiude (direttamente o fermando il processo)
    check_transition(SESSION_TRANSITIONS, q, SessionState.CLOSED)
    check_transition(SESSION_TRANSITIONS, q, SessionState.STOPPING)
    # senza ripiego attende il rinnovo della quota e torna in coda
    check_transition(SESSION_TRANSITIONS, q, SessionState.QUEUED)
    # mai di nuovo al lavoro senza passare dalla coda
    with pytest.raises(InvalidTransition):
        check_transition(SESSION_TRANSITIONS, q, SessionState.RUNNING)


S = SessionState
ATTESE = {
    S.QUEUED: {S.STARTING, S.CLOSED},
    S.STARTING: {S.RUNNING, S.FAILED, S.QUOTA_EXHAUSTED},
    S.RUNNING: {S.PAUSED, S.FROZEN, S.STOPPING, S.FAILED, S.QUOTA_EXHAUSTED},
    S.PAUSED: {S.RUNNING, S.STOPPING, S.QUEUED},
    S.QUOTA_EXHAUSTED: {S.QUEUED, S.CLOSED, S.STOPPING},
    S.FROZEN: {S.RUNNING, S.STOPPING},
    S.STOPPING: {S.STOPPED},
    S.STOPPED: {S.RESUMABLE, S.CLOSED},
    S.FAILED: {S.RESUMABLE, S.CLOSED},
    S.RESUMABLE: {S.QUEUED},
    S.CLOSED: set(),
}


def test_tabella_completa():
    assert set(SESSION_TRANSITIONS) == set(SessionState)
    assert {k: set(v) for k, v in SESSION_TRANSITIONS.items()} == ATTESE


@pytest.mark.parametrize("vecchio", list(SessionState))
@pytest.mark.parametrize("nuovo", list(SessionState))
def test_transizioni_cella_per_cella(vecchio, nuovo):
    if nuovo in ATTESE[vecchio]:
        check_transition(SESSION_TRANSITIONS, vecchio, nuovo)
        check_transition(SESSION_TRANSITIONS, vecchio.value, nuovo.value)
    else:
        with pytest.raises(InvalidTransition):
            check_transition(SESSION_TRANSITIONS, vecchio, nuovo)
