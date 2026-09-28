"""Test del bundle di divisione (T-030, RFC-010 SS4.2)."""

from __future__ import annotations

import json

import pytest

from ryzhuk_os import division_bundle as db
from ryzhuk_os.contracts.common import utc_now
from ryzhuk_os.contracts.work_order import Office
from ryzhuk_os.promotion import ApprovalToken


def _golden_file(tmp_path, rows):
    path = tmp_path / "golden.jsonl"
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    return path


def _golden_rows():
    return [
        {
            "id": "g1",
            "role": "pm",
            "input": "Vorrei un sito e-commerce",
            "checks": [["e-commerce", "negozio online"]],
        },
    ]


def _model_map():
    ref = {
        "simple": "anthropic/claude-haiku-5",
        "medium": "anthropic/claude-sonnet-5",
        "complex": "anthropic/claude-opus-5",
    }
    return {"pm": ref, "generator": ref, "critic": ref}


def _roles():
    return db.roles_from_office(Office.WEB, _model_map())


def _costs_ok():
    return [
        {"driver": "development", "median": 1.0, "p90": 2.0, "period": "2026-09", "samples": 10}
    ]


def _evaluation(score=0.9):
    return {
        "mean_score": score,
        "case_count": 1,
        "model": "anthropic/claude-sonnet-5",
        "evaluated_at": "2026-09-27T18:00:00Z",
    }


def _base_kwargs(tmp_path, *, score=0.9, costs=None):
    golden_path = _golden_file(tmp_path, _golden_rows())
    return dict(
        division="sviluppo-web",
        version="1.0.0",
        origin_id="office-sviluppo-web",
        os_version="0.9.0",
        os_commit="deadbeef",
        roles=_roles(),
        intake_instructions="Chiedi tipo di sito e scadenza.",
        golden_path=golden_path,
        evaluation=_evaluation(score),
        costs=costs if costs is not None else _costs_ok(),
        unit_ceilings=db.load_unit_ceilings(),
        vault_path=tmp_path / "vault.json",
    )


def _token_for(content_hash: str, *, valid=True):
    return ApprovalToken(
        id="owner-token-1",
        artifact_hash=content_hash if valid else content_hash[::-1],
        expires_at="2099-01-01T00:00:00Z",
    )


def _content_hash(tmp_path, **overrides):
    kwargs = _base_kwargs(tmp_path)
    kwargs.update(overrides)
    now = utc_now()
    bundle = db.compose_bundle(
        division=kwargs["division"],
        version=kwargs["version"],
        origin_id=kwargs["origin_id"],
        os_version=kwargs["os_version"],
        os_commit=kwargs["os_commit"],
        roles=kwargs["roles"],
        intake_instructions=kwargs["intake_instructions"],
        golden_path=kwargs["golden_path"],
        evaluation=kwargs["evaluation"],
        costs=kwargs["costs"],
        created_at=now,
    )
    # approved_by/approved_at fanno parte del contenuto firmato (si veda
    # `export_bundle`): il token di prova usa sempre questo id.
    bundle["approved_by"] = "owner-token-1"
    bundle["approved_at"] = now
    return db.compute_content_hash(bundle), now, kwargs


def test_bundle_deterministico_stesso_input_stesso_hash(tmp_path):
    content_hash, now, kwargs = _content_hash(tmp_path)
    token = _token_for(content_hash)
    bundle1, report1 = db.export_bundle(
        **kwargs, approval_token=token, now=now, out_path=tmp_path / "a.json"
    )
    bundle2, report2 = db.export_bundle(
        **kwargs, approval_token=token, now=now, out_path=tmp_path / "b.json"
    )
    assert report1.passed and report2.passed
    assert bundle1["content_hash"] == bundle2["content_hash"]
    assert bundle1["signature"] == bundle2["signature"]


def test_gate_rifiuta_punteggio_sotto_soglia(tmp_path):
    content_hash, now, kwargs = _content_hash(tmp_path, evaluation=_evaluation(0.5))
    kwargs["evaluation"] = _evaluation(0.5)
    token = _token_for(content_hash)
    with pytest.raises(db.GateError, match="golden"):
        db.export_bundle(**kwargs, approval_token=token, now=now, out_path=tmp_path / "x.json")
    assert not (tmp_path / "x.json").exists()


def test_gate_rifiuta_costo_sopra_il_tetto(tmp_path):
    over_ceiling = [
        {"driver": "development", "median": 1.0, "p90": 999.0, "period": "2026-09", "samples": 10}
    ]
    content_hash, now, kwargs = _content_hash(tmp_path, costs=over_ceiling)
    kwargs["costs"] = over_ceiling
    token = _token_for(content_hash)
    with pytest.raises(db.GateError, match="costs|tetto"):
        db.export_bundle(**kwargs, approval_token=token, now=now, out_path=tmp_path / "x.json")
    assert not (tmp_path / "x.json").exists()


def test_gate_rifiuta_segreto_nel_prompt(tmp_path):
    content_hash, now, kwargs = _content_hash(tmp_path)
    kwargs["intake_instructions"] = "Usa questa chiave: sk-abcdefghijklmnopqrstuvwx"
    token = _token_for(content_hash)  # hash sbagliato di proposito: comunque deve fermarsi prima
    with pytest.raises(db.GateError, match="secrets|segreto"):
        db.export_bundle(**kwargs, approval_token=token, now=now, out_path=tmp_path / "x.json")
    assert not (tmp_path / "x.json").exists()


def test_gate_rifiuta_token_di_approvazione_per_un_altro_hash(tmp_path):
    content_hash, now, kwargs = _content_hash(tmp_path)
    token = _token_for(content_hash, valid=False)
    with pytest.raises(db.GateError, match="approval|token"):
        db.export_bundle(**kwargs, approval_token=token, now=now, out_path=tmp_path / "x.json")
    assert not (tmp_path / "x.json").exists()


def test_gate_rifiuta_token_scaduto(tmp_path):
    content_hash, now, kwargs = _content_hash(tmp_path)
    token = ApprovalToken(id="t", artifact_hash=content_hash, expires_at="2020-01-01T00:00:00Z")
    with pytest.raises(db.GateError, match="approval|token"):
        db.export_bundle(**kwargs, approval_token=token, now=now, out_path=tmp_path / "x.json")


def test_modifica_dopo_la_firma_viene_rilevata(tmp_path):
    content_hash, now, kwargs = _content_hash(tmp_path)
    token = _token_for(content_hash)
    bundle, _ = db.export_bundle(
        **kwargs, approval_token=token, now=now, out_path=tmp_path / "a.json"
    )
    _, public_key = db.ensure_keypair(kwargs["vault_path"])
    assert db.verify_content_hash_signature(bundle["content_hash"], bundle["signature"], public_key)
    tampered = dict(bundle)
    tampered["division"] = "altra-divisione"
    tampered_hash = db.compute_content_hash(tampered)
    assert tampered_hash != bundle["content_hash"]
    assert not db.verify_content_hash_signature(tampered_hash, bundle["signature"], public_key)


def test_approvazione_per_unaltra_divisione_viene_rifiutata(tmp_path):
    content_hash_a, now, kwargs_a = _content_hash(tmp_path, division="sviluppo-web")
    kwargs_b = dict(kwargs_a)
    kwargs_b["division"] = "design-e-grafica"
    content_hash_b, _, _ = _content_hash(tmp_path, division="design-e-grafica")
    token_for_a = _token_for(content_hash_a)
    with pytest.raises(db.GateError, match="approval|token"):
        db.export_bundle(
            **kwargs_b, approval_token=token_for_a, now=now, out_path=tmp_path / "x.json"
        )


def test_scan_for_secrets_rileva_pattern_comuni():
    bundle = {"roles": [{"system_prompt": "password: SuperSegreto1!"}]}
    findings = db.scan_for_secrets(bundle)
    assert findings
