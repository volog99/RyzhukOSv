"""AS0, criteri 1 e 5: `Environment` fa andata e ritorno, passa lo schema, rifiuta gli esempi
non validi; la tabella degli stati dell'ambiente e' provata cella per cella."""

import json
from pathlib import Path

import jsonschema
import pytest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.environment import (
    ENV_TRANSITIONS,
    ContainerSpec,
    Environment,
    EnvState,
    InvalidTransition,
    check_transition,
)

SCHEMA = json.loads(
    (
        Path(__file__).resolve().parents[2] / "schemas" / "contracts" / "environment.schema.json"
    ).read_text(encoding="utf-8")
)


def ambiente(**cambi) -> Environment:
    dati = dict(
        env_id="env-1",
        name="Sito",
        project_id="prj-1",
        root="C:/progetti/sito",
        worktree_path="C:/progetti/sito/.worktrees/env-1",
        branch="lavoro/env-1",
        base_ref="main",
        isolation="container",
        container_spec=ContainerSpec(
            image="python:3.10-slim",
            mounts=("source=C:/progetti/sito/.worktrees/env-1,target=/work,type=bind",),
            container_env=("OPENAI_API_KEY", "PATH_EXTRA"),
            forward_ports=(8000,),
            post_create_command="pip install -e .",
        ),
        tools=("python", "git"),
        secret_refs=("a1b2c3d4e5f6",),
        capabilities=("sessioni_avvio",),
        network="allowlist",
        state="ready",
        created_at="2026-12-11T10:00:00Z",
        updated_at="2026-12-11T10:05:00Z",
        fingerprint="sha256:abc",
    )
    dati.update(cambi)
    return Environment(**dati)


def test_andata_e_ritorno_e_schema():
    env = ambiente()
    dati = env.to_dict()
    jsonschema.validate(dati, SCHEMA)
    assert Environment.from_dict(dati) == env
    assert decode_contract(encode_contract(env)) == env
    assert encode_contract(env)["contractType"] == "environment"


def test_minimo_con_valori_vuoti():
    env = Environment(env_id="env-2", name="Vuoto", root="C:/p")
    dati = env.to_dict()
    jsonschema.validate(dati, SCHEMA)
    assert env.state is EnvState.CREATING
    assert env.container_spec is None and dati["containerSpec"] is None
    assert Environment.from_dict(dati) == env
    # campi sconosciuti ignorati, mancanti al valore predefinito
    assert Environment.from_dict({**dati, "nuovo": 1}) == env


@pytest.mark.parametrize(
    "cambi",
    [
        {"env_id": ""},
        {"name": "  "},
        {"root": ""},
        {"isolation": "host"},
        {"network": "host"},
        {"state": "perso"},
        {"secret_refs": ("sk-ant-api03-finto",)},
        {"secret_refs": ("NOME=valore",)},
        {"secret_refs": ("con spazio",)},
        {"secret_refs": ("x" * 65,)},
        {"secret_refs": "a1b2c3d4e5f6"},
        {"tools": ("",)},
        {"schema_version": 0},
    ],
)
def test_esempi_non_validi_rifiutati_da_classe_e_schema(cambi):
    with pytest.raises(ContractValidationError):
        ambiente(**cambi)
    dati = ambiente().to_dict()
    chiave = {
        "env_id": "envId",
        "secret_refs": "secretRefs",
        "schema_version": "schemaVersion",
    }.get(next(iter(cambi)), next(iter(cambi)))
    valore = next(iter(cambi.values()))
    dati[chiave] = list(valore) if isinstance(valore, tuple) else valore
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA)


def test_secret_refs_solo_id_del_broker():
    # il broker indirizza le credenziali per id: 12 esadecimali minuscoli (`store._id`)
    assert ambiente(secret_refs=("a1b2c3d4e5f6", "000000000000")).secret_refs == (
        "a1b2c3d4e5f6",
        "000000000000",
    )
    assert ambiente(secret_refs=()).secret_refs == ()
    rifiutati = (
        "ghp_" + "A" * 36,
        "github_pat_finto",
        "AKIAFINTO1234567",
        "xoxb-finto",
        "hf_" + "a" * 34,
        "npm_" + "b" * 36,
        "c" * 40,
        "sk_test_abc",
        "chiave.github",
        "A1B2C3D4E5F6",
        "a1b2c3d4e5f",
        "a1b2c3d4e5f6a",
        "a1b2c3d4e5fg",
        "a1b2c3d4e5f6\n",
    )
    for valore in rifiutati:
        with pytest.raises(ContractValidationError):
            ambiente(secret_refs=(valore,))
        dati = ambiente().to_dict()
        dati["secretRefs"] = [valore]
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(dati, SCHEMA)


@pytest.mark.parametrize("nome", ["minuscolo", "1INIZIO", "CON-TRATTINO", "A=B", ""])
def test_container_env_solo_nomi_validi(nome):
    with pytest.raises(ContractValidationError):
        ContainerSpec(image="x", container_env=(nome,))
    dati = ambiente().to_dict()
    dati["containerSpec"]["containerEnv"] = [nome]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA)


def test_porte_fuori_intervallo():
    for porta in (0, 70000, True):
        with pytest.raises(ContractValidationError):
            ContainerSpec(image="x", forward_ports=(porta,))


ATTESE = {
    EnvState.CREATING: {EnvState.READY, EnvState.BROKEN},
    EnvState.READY: {EnvState.IN_USE, EnvState.BROKEN, EnvState.ARCHIVED},
    EnvState.IN_USE: {EnvState.READY, EnvState.BROKEN},
    EnvState.BROKEN: {EnvState.ARCHIVED},
    EnvState.ARCHIVED: {EnvState.DELETED},
    EnvState.DELETED: set(),
}


def test_tabella_completa():
    assert set(ENV_TRANSITIONS) == set(EnvState)
    assert {k: set(v) for k, v in ENV_TRANSITIONS.items()} == ATTESE


@pytest.mark.parametrize("vecchio", list(EnvState))
@pytest.mark.parametrize("nuovo", list(EnvState))
def test_transizioni_cella_per_cella(vecchio, nuovo):
    if nuovo in ATTESE[vecchio]:
        check_transition(ENV_TRANSITIONS, vecchio, nuovo)
        check_transition(ENV_TRANSITIONS, vecchio.value, nuovo.value)
    else:
        with pytest.raises(InvalidTransition):
            check_transition(ENV_TRANSITIONS, vecchio, nuovo)


def test_transizione_con_stato_sconosciuto():
    with pytest.raises(InvalidTransition):
        check_transition(ENV_TRANSITIONS, "perso", "ready")
    with pytest.raises(InvalidTransition):
        check_transition(ENV_TRANSITIONS, "", "")
