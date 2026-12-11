"""AS0, criterio 1: `ManagerDecision` fa andata e ritorno, passa lo schema e rifiuta gli
esempi non validi."""

import json
from pathlib import Path

import jsonschema
import pytest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.manager_decision import DecisionState, ManagerDecision, Rule

SCHEMA = json.loads(
    (
        Path(__file__).resolve().parents[2]
        / "schemas"
        / "contracts"
        / "manager-decision.schema.json"
    ).read_text(encoding="utf-8")
)


def decisione(**cambi) -> ManagerDecision:
    dati = dict(
        decision_id="dec-1",
        rule="R1",
        inputs={"sogliaMinuti": 15, "minutiFermo": 17.5, "foreground": False, "nota": "x"},
        action="pausa",
        targets=("ses-1", "ses-2"),
        state="applicata",
        reason="sessione ferma da 17 minuti",
        created_at="2026-12-11T10:00:00Z",
    )
    dati.update(cambi)
    return ManagerDecision(**dati)


def test_andata_e_ritorno_e_schema():
    dec = decisione()
    dati = dec.to_dict()
    jsonschema.validate(dati, SCHEMA)
    assert ManagerDecision.from_dict(dati) == dec
    assert decode_contract(encode_contract(dec)) == dec
    assert encode_contract(dec)["contractType"] == "manager-decision"
    assert dec.rule is Rule.R1 and dec.state is DecisionState.APPLICATA


def test_proposta_minima():
    dec = ManagerDecision(
        decision_id="dec-2", rule="R6", action="pulizia", reason="orfani", state="proposta"
    )
    dati = dec.to_dict()
    jsonschema.validate(dati, SCHEMA)
    assert dati["inputs"] == {} and dati["targets"] == []
    assert ManagerDecision.from_dict({**dati, "nuovo": 0}) == dec


def test_stati_ammessi():
    assert {s.value for s in DecisionState} == {
        "proposta",
        "applicata",
        "forzata",
        "annullata",
        "rifiutata",
    }
    assert {r.value for r in Rule} == {f"R{n}" for n in range(1, 9)}


@pytest.mark.parametrize(
    "cambi",
    [
        {"decision_id": ""},
        {"rule": "R9"},
        {"state": "in_attesa"},
        {"action": " "},
        {"reason": ""},
        {"targets": ("",)},
        {"inputs": {"": 1}},
        {"inputs": {"lista": [1, 2]}},
        {"inputs": "soglia=15"},
    ],
)
def test_esempi_non_validi(cambi):
    with pytest.raises(ContractValidationError):
        decisione(**cambi)
    nome, valore = next(iter(cambi.items()))
    dati = decisione().to_dict()
    dati[{"decision_id": "decisionId"}.get(nome, nome)] = (
        list(valore) if isinstance(valore, tuple) else valore
    )
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA)
