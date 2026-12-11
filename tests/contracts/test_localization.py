"""PG1: contratti `LocalizationCandidate` e `LocalizationResult` (spec Progetti, sezione 9).

Casi vietati della tabella: percorso assoluto o con `..`, `line_start > line_end`, piu' di 10
candidati, `cost_usd` presente al livello 0.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.localization import (
    MAX_CANDIDATES,
    CandidateSource,
    LocalizationCandidate,
    LocalizationResult,
)

_SCHEMI = Path(__file__).resolve().parents[2] / "schemas" / "contracts"
SCHEMA_CANDIDATE = json.loads(
    (_SCHEMI / "localization-candidate.schema.json").read_text(encoding="utf-8")
)
SCHEMA_RESULT = json.loads(
    (_SCHEMI / "localization-result.schema.json").read_text(encoding="utf-8")
)
RH = "sha256:" + "c" * 64


def candidato(**cambi) -> LocalizationCandidate:
    dati = dict(
        path="ryzhuk_os/server.py",
        symbols=("snapshot",),
        line_start=410,
        line_end=430,
        reason="definisce snapshot",
        confidence=0.8,
        source=CandidateSource.MAP,
    )
    dati.update(cambi)
    return LocalizationCandidate(**dati)


def risultato(**cambi) -> LocalizationResult:
    dati = dict(
        project_id="prj-1",
        request_hash=RH,
        level=1,
        candidates=(candidato(), candidato(path="ryzhuk_os/store.py", source="both")),
        unknowns=("dove nasce la cache",),
        cost_usd=0.12,
    )
    dati.update(cambi)
    return LocalizationResult(**dati)


# ------------------------------------------------------------------ candidato


def test_candidato_andata_e_ritorno_e_schema():
    c = candidato()
    dati = c.to_dict()
    jsonschema.validate(dati, SCHEMA_CANDIDATE)
    assert LocalizationCandidate.from_dict(dati) == c
    assert decode_contract(encode_contract(c)) == c


def test_candidato_file_intero_con_righe_a_zero():
    c = LocalizationCandidate.from_dict({"path": "README.md", "confidence": 0.1})
    assert (c.line_start, c.line_end) == (0, 0)
    assert c.source is CandidateSource.MAP
    jsonschema.validate(c.to_dict(), SCHEMA_CANDIDATE)


@pytest.mark.parametrize(
    "cambi",
    [
        {"path": "/home/x/a.py"},
        {"path": "../a.py"},
        {"path": "a/../../b.py"},
        {"path": "D:/a.py"},
        {"path": ""},
        {"lineStart": 0, "lineEnd": 10},
        {"lineStart": 5, "lineEnd": 0},
        {"lineStart": -1},
        {"confidence": 1.5},
        {"confidence": -0.1},
        {"confidence": "alta"},
        {"source": "intuito"},
        {"symbols": "snapshot"},
        {"schemaVersion": 0},
    ],
)
def test_candidato_non_valido_rifiutato_da_classe_e_schema(cambi):
    dati = candidato().to_dict()
    dati.update(cambi)
    with pytest.raises(ContractValidationError):
        LocalizationCandidate.from_dict(dati)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA_CANDIDATE)


def test_righe_al_contrario_rifiutate():
    # Il confronto fra due campi non si esprime nello schema JSON: lo controlla la classe.
    with pytest.raises(ContractValidationError, match="lineStart"):
        candidato(line_start=20, line_end=10)
    assert candidato(line_start=7, line_end=7).line_end == 7


# ------------------------------------------------------------------ risultato


def test_risultato_andata_e_ritorno_e_schema():
    r = risultato()
    dati = r.to_dict()
    jsonschema.validate(dati, SCHEMA_RESULT)
    assert LocalizationResult.from_dict(dati) == r
    assert decode_contract(encode_contract(r)) == r
    assert isinstance(r.candidates[1], LocalizationCandidate)


def test_livello_zero_senza_costo_e_chiave_assente():
    r = risultato(level=0, cost_usd=None)
    dati = r.to_dict()
    assert "costUsd" not in dati
    jsonschema.validate(dati, SCHEMA_RESULT)
    assert LocalizationResult.from_dict(dati) == r


@pytest.mark.parametrize(
    "cambi",
    [
        {"level": 0},  # costo presente al livello 0
        {"level": 4},
        {"level": -1},
        {"projectId": ""},
        {"requestHash": "c" * 64},
        {"requestHash": "sha256:corto"},
        {"costUsd": -1},
        {"costUsd": "1"},
        {"candidates": [candidato().to_dict()] * (MAX_CANDIDATES + 1)},
        {"candidates": [{**candidato().to_dict(), "path": "../x.py"}]},
        {"unknowns": [""]},
    ],
)
def test_risultato_non_valido_rifiutato_da_classe_e_schema(cambi):
    dati = risultato().to_dict()
    dati.update(cambi)
    with pytest.raises(ContractValidationError):
        LocalizationResult.from_dict(dati)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA_RESULT)


def test_dieci_candidati_ammessi():
    r = risultato(candidates=(candidato(),) * MAX_CANDIDATES)
    jsonschema.validate(r.to_dict(), SCHEMA_RESULT)


def test_schema_del_risultato_usa_lo_stesso_candidato():
    copia = dict(SCHEMA_RESULT["$defs"]["candidate"])
    atteso = {k: v for k, v in SCHEMA_CANDIDATE.items() if k not in ("$schema", "$id", "title")}
    assert copia == atteso
