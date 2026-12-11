"""PG1: contratto `ProjectRulesChoice` (spec Progetti, sezione 9).

Andata e ritorno, parita' tra classe e schema JSON, casi vietati della tabella: somma dei byte
oltre 32 KiB, percorsi assoluti o con `..`, `kept_items` fuori dal modo `partial`.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.project_rules import (
    MAX_RULES_BYTES,
    ProjectRulesChoice,
    RuleMode,
    RuleSource,
    RuleStatus,
)

SCHEMA = json.loads(
    (
        Path(__file__).resolve().parents[2]
        / "schemas"
        / "contracts"
        / "project-rules-choice.schema.json"
    ).read_text(encoding="utf-8")
)
H = "a" * 64


def scelta_parziale() -> ProjectRulesChoice:
    return ProjectRulesChoice(
        mode=RuleMode.PARTIAL,
        sources=(RuleSource("AGENTS.md", H, 1200), RuleSource("docs/CLAUDE.md", "b" * 64, 300)),
        kept_items=("usa ruff", "test prima del codice"),
        decided_at="2026-12-11T10:00:00Z",
    )


def test_andata_e_ritorno_e_schema():
    scelta = scelta_parziale()
    dati = scelta.to_dict()
    jsonschema.validate(dati, SCHEMA)
    assert ProjectRulesChoice.from_dict(dati) == scelta
    assert decode_contract(encode_contract(scelta)) == scelta
    assert scelta.status is RuleStatus.VALID
    assert dati["sources"][0] == {"path": "AGENTS.md", "sha256": H, "bytes": 1200}


def test_valori_vuoti_al_predefinito():
    scelta = ProjectRulesChoice.from_dict({"mode": "ignore", "sources": None})
    assert scelta.sources == () and scelta.kept_items == ()
    assert scelta.decided_at == "" and scelta.status is RuleStatus.VALID
    jsonschema.validate(scelta.to_dict(), SCHEMA)


@pytest.mark.parametrize(
    "cambi",
    [
        {"mode": "forse"},
        {"mode": None},
        {"status": "vecchio"},
        {"sources": [{"path": "/etc/passwd", "sha256": H, "bytes": 1}]},
        {"sources": [{"path": "C:\\regole.md", "sha256": H, "bytes": 1}]},
        {"sources": [{"path": "../fuori.md", "sha256": H, "bytes": 1}]},
        {"sources": [{"path": "docs/../../fuori.md", "sha256": H, "bytes": 1}]},
        {"sources": [{"path": "docs\\..\\x.md", "sha256": H, "bytes": 1}]},
        {"sources": [{"path": "", "sha256": H, "bytes": 1}]},
        {"sources": [{"path": "a.md", "sha256": "corto", "bytes": 1}]},
        {"sources": [{"path": "a.md", "sha256": "A" * 64, "bytes": 1}]},
        {"sources": [{"path": "a.md", "sha256": H, "bytes": -1}]},
        {"sources": [{"path": "a.md", "sha256": H, "bytes": MAX_RULES_BYTES + 1}]},
        {"sources": "AGENTS.md"},
        {"mode": "follow"},  # kept_items solo con partial
        {"mode": "ignore"},
        {"keptItems": ["  "]},
        {"schemaVersion": 0},
    ],
)
def test_valori_non_validi_rifiutati_da_classe_e_schema(cambi):
    dati = scelta_parziale().to_dict()
    dati.update(cambi)
    with pytest.raises(ContractValidationError):
        ProjectRulesChoice.from_dict(dati)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA)


def test_somma_dei_byte_oltre_32_kib_rifiutata():
    # La somma non si esprime nello schema JSON: la controlla solo la classe.
    meta = MAX_RULES_BYTES // 2
    ProjectRulesChoice(
        mode="follow", sources=(RuleSource("a.md", H, meta), RuleSource("b.md", H, meta))
    )
    with pytest.raises(ContractValidationError, match="32 KiB"):
        ProjectRulesChoice(
            mode="follow",
            sources=(RuleSource("a.md", H, meta), RuleSource("b.md", H, meta + 1)),
        )


def test_kept_items_solo_con_partial():
    with pytest.raises(ContractValidationError, match="partial"):
        ProjectRulesChoice(mode=RuleMode.FOLLOW, kept_items=("una regola",))
    assert ProjectRulesChoice(mode=RuleMode.PARTIAL, kept_items=("una",)).kept_items == ("una",)
