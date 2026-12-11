"""PG1: contratto `GitHubActionRequest` (spec Progetti, sezione 9).

`state_hash` e' l'impronta di tutti gli altri campi: un cambio di un campo la cambia, e una
richiesta con l'impronta vecchia e' rifiutata. Niente `force`, ne' come campo ne' nel branch.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.github_action import GitHubAction, GitHubActionRequest

SCHEMA = json.loads(
    (
        Path(__file__).resolve().parents[2]
        / "schemas"
        / "contracts"
        / "github-action-request.schema.json"
    ).read_text(encoding="utf-8")
)
C1 = "1" * 40
C2 = "2" * 40


def richiesta(**cambi) -> GitHubActionRequest:
    dati = dict(
        action=GitHubAction.OPEN_PR,
        repo="capo/progetto",
        branch="tappa/pg1-contratti",
        commits=(C1, C2),
        files=("ryzhuk_os/contracts/project_card.py",),
        title="PG1: contratti",
        body="Cosa cambia",
    )
    dati.update(cambi)
    return GitHubActionRequest(**dati)


def test_andata_e_ritorno_e_schema():
    r = richiesta()
    dati = r.to_dict()
    jsonschema.validate(dati, SCHEMA)
    assert r.state_hash.startswith("sha256:") and len(r.state_hash) == 71
    assert GitHubActionRequest.from_dict(dati) == r
    assert decode_contract(encode_contract(r)) == r


def test_impronta_stabile():
    assert richiesta().state_hash == richiesta().state_hash
    assert richiesta().state_hash == richiesta().fingerprint()


@pytest.mark.parametrize(
    "cambi",
    [
        {"action": GitHubAction.PUSH},
        {"repo": "capo/altro"},
        {"branch": "tappa/pg2"},
        {"commits": (C1,)},
        {"commits": (C2, C1)},
        {"files": ("altro.py",)},
        {"title": "PG1: contratti!"},
        {"body": "Cosa cambia."},
    ],
)
def test_ogni_campo_cambia_l_impronta(cambi):
    assert richiesta(**cambi).state_hash != richiesta().state_hash


def test_impronta_vecchia_rifiutata():
    dati = richiesta().to_dict()
    dati["branch"] = "main-2"
    with pytest.raises(ContractValidationError, match="impronta"):
        GitHubActionRequest.from_dict(dati)


def test_force_rifiutato():
    dati = richiesta().to_dict()
    dati["force"] = True
    with pytest.raises(ContractValidationError, match="force"):
        GitHubActionRequest.from_dict(dati)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA)
    assert "force" not in GitHubActionRequest.__dataclass_fields__


@pytest.mark.parametrize(
    "cambi",
    [
        {"action": "force_push"},
        {"action": "merge"},
        {"repo": "solo-nome"},
        {"repo": "https://github.com/capo/progetto"},
        {"branch": "+main"},  # refspec di push forzato
        {"branch": "-f"},
        {"branch": "a..b"},
        {"branch": "con spazio"},
        {"branch": ""},
        {"commits": ["abc123"]},
        {"commits": ["G" * 40]},
        {"commits": "1" * 40},
        {"files": ["/etc/passwd"]},
        {"files": ["../fuori.py"]},
        {"stateHash": "md5:1"},
        {"title": ""},  # una PR senza titolo
        {"action": "push", "commits": []},  # un push senza commit
        {"schemaVersion": 0},
    ],
)
def test_non_valido_rifiutato_da_classe_e_schema(cambi):
    base = richiesta(**({"action": "push"} if cambi.get("action") == "push" else {}))
    dati = base.to_dict()
    dati.update(cambi)
    # Senza l'impronta la classe la ricalcola: cosi' l'errore e' quello del campo, non dell'impronta.
    senza_impronta = {k: v for k, v in dati.items() if k != "stateHash" or "stateHash" in cambi}
    with pytest.raises(ContractValidationError):
        GitHubActionRequest.from_dict(senza_impronta)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA)


def test_push_senza_titolo_ammesso():
    r = richiesta(action="push", title="", body="")
    jsonschema.validate(r.to_dict(), SCHEMA)
    assert GitHubActionRequest.from_dict(r.to_dict()) == r
