"""PG1: contratti `ProjectCard` e `ProjectRecipe` (spec Progetti, sezione 9).

Casi vietati della tabella: `remote_url` che non e' `https://github.com/...`, `work_branch`
uguale a `default_branch`, `argv` come stringa per la shell invece di una lista di stringhe.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.project_card import (
    MapStatus,
    ProjectCard,
    ProjectOrigin,
    ProjectRecipe,
    RecipeConfidence,
    RecipeKind,
)
from ryzhuk_os.contracts.project_rules import ProjectRulesChoice, RuleSource

_SCHEMI = Path(__file__).resolve().parents[2] / "schemas" / "contracts"
SCHEMA = json.loads((_SCHEMI / "project-card.schema.json").read_text(encoding="utf-8"))
SCHEMA_RULES = json.loads(
    (_SCHEMI / "project-rules-choice.schema.json").read_text(encoding="utf-8")
)


def scheda(**cambi) -> ProjectCard:
    dati = dict(
        project_id="prj-1",
        name="Progetto finto",
        origin=ProjectOrigin.GITHUB,
        root="/tmp/progetti/finto",
        remote_url="https://github.com/capo/finto",
        work_branch="tappa/pg1",
        last_used_at="2026-12-11T10:00:00Z",
        default_branch="main",
        deep_summary="Un progetto finto per i test.",
        map_status=MapStatus.READY,
        recipes=(
            ProjectRecipe(
                kind=RecipeKind.TEST,
                argv=("python", "-m", "pytest", "-q"),
                source_file="pyproject.toml",
                source_line=12,
                confidence=RecipeConfidence.HIGH,
            ),
        ),
        rules_choice=ProjectRulesChoice(
            mode="follow", sources=(RuleSource("AGENTS.md", "a" * 64, 100),)
        ),
    )
    dati.update(cambi)
    return ProjectCard(**dati)


def test_andata_e_ritorno_e_schema():
    card = scheda()
    dati = card.to_dict()
    jsonschema.validate(dati, SCHEMA)
    assert ProjectCard.from_dict(dati) == card
    assert decode_contract(encode_contract(card)) == card
    assert dati["recipes"][0]["argv"] == ["python", "-m", "pytest", "-q"]
    assert dati["recipes"][0]["confidence"] == "alta"
    assert isinstance(ProjectCard.from_dict(dati).rules_choice, ProjectRulesChoice)


def test_valori_vuoti_al_predefinito():
    card = ProjectCard.from_dict(
        {"projectId": "prj-2", "name": "Locale", "origin": "local", "root": "/tmp/x"}
    )
    assert card.remote_url == "" and card.work_branch == "" and card.default_branch == ""
    assert card.map_status is MapStatus.NONE and card.recipes == () and card.rules_choice is None
    assert card.archived is False
    jsonschema.validate(card.to_dict(), SCHEMA)


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/capo/finto",
        "https://gitlab.com/capo/finto",
        "https://github.com.evil.io/capo/finto",
        "https://token@github.com/capo/finto",
        "git@github.com:capo/finto.git",
        "https://github.com/capo",
        "https://github.com/capo/..",
        "https://github.com/capo/finto/../altro",
        "file:///home/capo/finto",
    ],
)
def test_remote_url_solo_github_https(url):
    dati = scheda().to_dict()
    dati["remoteUrl"] = url
    with pytest.raises(ContractValidationError):
        ProjectCard.from_dict(dati)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA)


def test_remote_url_con_git_ammesso():
    jsonschema.validate(scheda(remote_url="https://github.com/capo/finto.git").to_dict(), SCHEMA)


def test_work_branch_uguale_a_default_rifiutato():
    # Il confronto fra due campi non si esprime nello schema JSON: lo controlla la classe.
    with pytest.raises(ContractValidationError, match="default"):
        scheda(work_branch="main")
    with pytest.raises(ContractValidationError, match="default"):
        ProjectCard.from_dict({**scheda().to_dict(), "workBranch": "main"})


def _ricetta(**cambi) -> dict:
    dati = scheda().to_dict()
    dati["recipes"] = [{**dati["recipes"][0], **cambi}]
    return dati


@pytest.mark.parametrize(
    "cambi",
    [
        {"argv": "python -m pytest -q"},  # stringa per la shell
        {"argv": []},
        {"argv": ["python", ""]},
        {"argv": ["python", 3]},
        {"kind": "deploy"},
        {"confidence": "high"},
        {"sourceFile": "/etc/Makefile"},
        {"sourceFile": "../Makefile"},
        {"sourceLine": 0},
    ],
)
def test_ricetta_non_valida_rifiutata_da_classe_e_schema(cambi):
    dati = _ricetta(**cambi)
    with pytest.raises(ContractValidationError):
        ProjectCard.from_dict(dati)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA)


@pytest.mark.parametrize(
    "cambi",
    [
        {"projectId": ""},
        {"name": None},
        {"origin": "gitlab"},
        {"root": ""},
        {"mapStatus": "quasi"},
        {"archived": "no"},
        {"workBranch": "+main"},
        {"defaultBranch": "con spazio"},
        {"recipes": "pytest"},
        {"rulesChoice": {"mode": "ignore", "keptItems": ["x"]}},
        {"schemaVersion": 0},
    ],
)
def test_scheda_non_valida_rifiutata_da_classe_e_schema(cambi):
    dati = scheda().to_dict()
    dati.update(cambi)
    with pytest.raises(ContractValidationError):
        ProjectCard.from_dict(dati)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA)


def test_schema_della_scheda_usa_la_stessa_scelta_delle_regole():
    copia = SCHEMA["$defs"]["rulesChoice"]
    atteso = {k: v for k, v in SCHEMA_RULES.items() if k not in ("$schema", "$id", "title")}
    assert copia == atteso
