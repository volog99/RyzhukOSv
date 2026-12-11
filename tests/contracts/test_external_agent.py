"""S16a, criteri 1, 2 e 5: `ExternalAgentRun` fa andata e ritorno, passa lo schema e rifiuta le
combinazioni vietate dallo spec (sez. 5 e 9): abbonamento Anthropic fuori da Claude Code, chiave
API senza contatore di costo, esecuzione in cloud senza riserva della porta dei costi."""

import json
from pathlib import Path

import jsonschema
import pytest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.external_agent import (
    DEFAULT_EXCLUSIONS,
    SECRET_VARIABLES,
    AccessMode,
    CostCounter,
    ExternalAgentRun,
    ExternalCli,
    RunEnvironment,
    is_excluded,
)

SCHEMA = json.loads(
    (
        Path(__file__).resolve().parents[2]
        / "schemas"
        / "contracts"
        / "external-agent-run.schema.json"
    ).read_text(encoding="utf-8")
)


def corsa(**cambi) -> ExternalAgentRun:
    dati = dict(
        run_id="run-1",
        cli="claude-code",
        environment="local",
        access_mode="api_key",
        provider="anthropic",
        cost_counter="max-budget-usd",
        worktree="C:/finto/worktree/run-1",
        budget_usd=0.5,
        permission_tool="mcp__ryzhuk__approve",
        guard_reservation_id="res-1",
    )
    dati.update(cambi)
    return ExternalAgentRun(**dati)


def test_andata_e_ritorno_e_schema():
    run = corsa()
    dati = run.to_dict()
    jsonschema.validate(dati, SCHEMA)
    assert ExternalAgentRun.from_dict(dati) == run
    assert decode_contract(encode_contract(run)) == run
    assert encode_contract(run)["contractType"] == "external-agent-run"
    assert run.cli is ExternalCli.CLAUDE_CODE
    assert run.environment is RunEnvironment.LOCAL
    assert run.access_mode is AccessMode.API_KEY
    assert run.cost_counter is CostCounter.MAX_BUDGET_USD
    # le esclusioni predefinite ci sono sempre
    assert set(DEFAULT_EXCLUSIONS) <= set(run.exclusions)


def test_minimo_con_valori_vuoti():
    run = ExternalAgentRun(
        run_id="run-2",
        cli="codex",
        access_mode="subscription",
        provider="openai",
        worktree="C:/finto/wt",
    )
    dati = run.to_dict()
    jsonschema.validate(dati, SCHEMA)
    assert run.environment is RunEnvironment.LOCAL
    assert run.cost_counter is CostCounter.NONE
    assert run.budget_usd == 0
    assert run.permission_tool == "" and run.guard_reservation_id == ""
    assert run.exclusions == DEFAULT_EXCLUSIONS
    assert ExternalAgentRun.from_dict(dati) == run
    assert ExternalAgentRun.from_dict({**dati, "nuovo": 1}) == run
    # esclusioni vuote o nulle: restano le predefinite
    assert ExternalAgentRun.from_dict({**dati, "exclusions": None}).exclusions == DEFAULT_EXCLUSIONS
    assert ExternalAgentRun.from_dict({**dati, "exclusions": []}).exclusions == DEFAULT_EXCLUSIONS


def test_esclusioni_in_piu_si_aggiungono_alle_predefinite():
    run = corsa(exclusions=("segreti.txt",))
    assert run.exclusions[: len(DEFAULT_EXCLUSIONS)] == DEFAULT_EXCLUSIONS
    assert "segreti.txt" in run.exclusions
    # nessun doppione se il chiamante ripete una predefinita
    assert corsa(exclusions=(".env",)).exclusions == DEFAULT_EXCLUSIONS


@pytest.mark.parametrize("cli", ["codex", "gemini-cli", "copilot-cli"])
def test_abbonamento_anthropic_solo_con_claude_code(cli):
    with pytest.raises(ContractValidationError, match="Claude Code"):
        corsa(cli=cli, access_mode="subscription", provider="anthropic", cost_counter="none")
    # maiuscole o spazi nel fornitore non aggirano la regola
    with pytest.raises(ContractValidationError):
        corsa(cli=cli, access_mode="subscription", provider=" Anthropic ", cost_counter="none")


def test_abbonamento_anthropic_con_claude_code_ammesso():
    run = corsa(access_mode="subscription", cost_counter="none", budget_usd=0)
    assert run.secret_variable() == ""


@pytest.mark.parametrize("cli", ["claude-code", "codex", "gemini-cli", "copilot-cli"])
def test_chiave_api_senza_contatore_rifiutata(cli):
    with pytest.raises(ContractValidationError, match="contatore"):
        corsa(cli=cli, access_mode="api_key", provider="x", cost_counter="none")


def test_cloud_senza_riserva_rifiutato():
    with pytest.raises(ContractValidationError, match="riserva"):
        corsa(environment="cloud", guard_reservation_id="")
    with pytest.raises(ContractValidationError, match="riserva"):
        corsa(environment="cloud", guard_reservation_id="   ")
    assert corsa(environment="cloud").environment is RunEnvironment.CLOUD


def test_tetto_della_cli_solo_per_claude_code_e_mai_a_zero():
    with pytest.raises(ContractValidationError, match="max-budget-usd"):
        corsa(cli="codex", provider="openai", cost_counter="max-budget-usd")
    with pytest.raises(ContractValidationError, match="budget"):
        corsa(budget_usd=0)
    assert corsa(cli="codex", provider="openai", cost_counter="ccusage").cli is ExternalCli.CODEX


def test_gemini_in_abbonamento_non_pilotabile():
    with pytest.raises(ContractValidationError, match="Gemini"):
        corsa(cli="gemini-cli", access_mode="subscription", provider="google", cost_counter="none")


def test_variabile_del_segreto_per_cli():
    assert set(SECRET_VARIABLES) == set(ExternalCli)
    assert corsa().secret_variable() == "ANTHROPIC_API_KEY"
    codex = corsa(cli="codex", provider="openai", cost_counter="ccusage")
    assert codex.secret_variable() == "OPENAI_API_KEY"
    gemini = corsa(cli="gemini-cli", provider="google", cost_counter="ccusage")
    assert gemini.secret_variable() == "GEMINI_API_KEY"
    # in abbonamento nessuna chiave passa alla CLI
    assert (
        corsa(
            cli="codex", access_mode="subscription", provider="openai", cost_counter="none"
        ).secret_variable()
        == ""
    )


@pytest.mark.parametrize(
    "cambi",
    [
        {"run_id": ""},
        {"cli": "aider"},
        {"environment": "remoto"},
        {"access_mode": "gratis"},
        {"cost_counter": "a-occhio"},
        {"worktree": ""},
        {"provider": ""},
        {"budget_usd": -1},
        {"exclusions": ("",)},
        {"schema_version": 0},
    ],
)
def test_esempi_non_validi_rifiutati_da_classe_e_schema(cambi):
    with pytest.raises(ContractValidationError):
        corsa(**cambi)
    dati = corsa().to_dict()
    chiave = {
        "run_id": "runId",
        "access_mode": "accessMode",
        "cost_counter": "costCounter",
        "budget_usd": "budgetUsd",
        "schema_version": "schemaVersion",
    }.get(next(iter(cambi)), next(iter(cambi)))
    valore = next(iter(cambi.values()))
    dati[chiave] = list(valore) if isinstance(valore, tuple) else valore
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA)


@pytest.mark.parametrize(
    "percorso",
    [
        ".env",
        ".ENV",
        "sotto/.env",
        "sotto/.Env.local",
        ".env.production",
        "data/x.db",
        "DATA/x.db",
        "Data",
        "vault/k",
        "VAULT/K",
        ".git/config",
        "a\\.env",
        "vendor/lib/.git/config",
        "sotto/.GIT",
        ".envrc",
        "sotto/.envrc",
        "prod.env",
        "config/Local.ENV",
        ".env.example",
    ],
)
def test_percorsi_esclusi_anche_con_maiuscole(percorso):
    assert is_excluded(percorso, DEFAULT_EXCLUSIONS)


@pytest.mark.parametrize(
    "percorso",
    [
        "README.md",
        "ryzhuk_os/data_flow.py",
        "docs/data/schema.md",
        "src/vault_view.py",
        "environment.py",
        ".envrc.example.md/x",
        ".gitignore",
        ".github/workflows/tests.yml",
        "docs/environment.md",
        "",
    ],
)
def test_percorsi_legittimi_non_esclusi(percorso):
    assert not is_excluded(percorso, DEFAULT_EXCLUSIONS)


@pytest.mark.parametrize(
    "cambi",
    [
        {"cli": "codex", "accessMode": "subscription", "costCounter": "none"},
        {"cli": "gemini-cli", "accessMode": "subscription", "costCounter": "none"},
        {"costCounter": "none"},
        {"cli": "codex", "provider": "openai"},
        {"budgetUsd": 0},
        {"environment": "cloud", "guardReservationId": ""},
        {"exclusions": [".env"]},
    ],
)
def test_le_regole_valgono_anche_nello_schema(cambi):
    dati = {**corsa().to_dict(), **cambi}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA)
