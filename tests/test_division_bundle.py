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


# --------------------------------------------------- canonicalizzazione numeri


@pytest.mark.parametrize(
    "value,expected",
    [
        (0.00005, "0.00005"),
        (1e-7, "1e-7"),
        (1e21, "1e+21"),
        (123.456, "123.456"),
        (-0.0, "0"),
        (0.0, "0"),
        (1.0, "1"),
        (10.0, "10"),
        (-5.5, "-5.5"),
        (100, "100"),
        # 2**60 e' esatto in float64, ma la rappresentazione decimale piu' corta
        # che vi torna (round-trip) e' questa, sia in Python sia in JS: entrambi
        # usano lo stesso algoritmo "shortest round-trip" sulle stesse cifre.
        (2**60, "1152921504606847000"),
        (1e20, "100000000000000000000"),
        (1.5e16, "15000000000000000"),
    ],
)
def test_js_number_string_come_number_prototype_tostring(value, expected):
    if isinstance(value, int):
        assert db._js_number_string(float(value)) == expected
    else:
        assert db._js_number_string(value) == expected


def test_content_hash_stabile_con_costi_piccoli(tmp_path):
    """Un costo con `p90=0.00005` non deve produrre `5e-05` nel canonico."""
    content_hash, now, kwargs = _content_hash(
        tmp_path,
        costs=[
            {
                "driver": "text",
                "median": 0.00001,
                "p90": 0.00005,
                "period": "2026-09",
                "samples": 10,
            }
        ],
    )
    kwargs["costs"] = [
        {"driver": "text", "median": 0.00001, "p90": 0.00005, "period": "2026-09", "samples": 10}
    ]
    token = _token_for(content_hash)
    bundle, report = db.export_bundle(
        **kwargs, approval_token=token, now=now, out_path=tmp_path / "small_costs.json"
    )
    assert report.passed
    raw = (tmp_path / "small_costs.json").read_text(encoding="utf-8")
    assert "5e-05" not in raw
    assert "0.00005" in raw


# ------------------------------------------------------------- scanner segreti


def test_scan_for_secrets_rileva_openai_e_stripe():
    bundle = {
        "intake": {"instructions": "chiave: sk-proj-abcdefghijklmnopqrstuvwxyz0123456789"},
        "roles": [{"system_prompt": "usa sk_live_ABCDEFGHIJ1234567890"}],
    }
    findings = db.scan_for_secrets(bundle)
    assert any("openai" in f for f in findings)
    assert any("stripe" in f for f in findings)


def test_scan_for_secrets_rileva_segreto_in_base64():
    import base64 as _b64

    secret = "sk-proj-" + "x" * 40
    encoded = _b64.b64encode(secret.encode("utf-8")).decode("ascii")
    bundle = {"intake": {"instructions": f"vedi allegato: {encoded}"}}
    findings = db.scan_for_secrets(bundle)
    assert any("base64" in f for f in findings)


def test_scan_for_secrets_rileva_segreto_spezzato_su_due_righe():
    # Nessuna delle due righe da sola supera i 20 caratteri richiesti dal
    # pattern dopo "sk-": solo il testo unito le supera.
    bundle = {"intake": {"instructions": "sk-abc\ndefghijklmnopqrstuvwxyz1234567890"}}
    findings = db.scan_for_secrets(bundle)
    assert any("piu' righe" in f for f in findings)


def test_scan_for_secrets_rileva_token_ad_alta_entropia():
    bundle = {"intake": {"instructions": "token: aZ9kQ2mN8pR4vT6wX1yB3cD5fG7hJ0lK"}}
    findings = db.scan_for_secrets(bundle)
    assert any("entropia" in f for f in findings)


# ------------------------------------------------------------------ limiti


def test_check_limits_rifiuta_oltre_50_casi_golden():
    bundle = {
        "golden": [{"input": "x"} for _ in range(51)],
        "roles": [],
        "intake": {"instructions": "ok"},
    }
    problems = db.check_limits(bundle)
    assert any("golden" in p for p in problems)


def test_check_limits_rifiuta_system_prompt_troppo_lungo():
    bundle = {
        "golden": [],
        "roles": [{"role": "pm", "system_prompt": "x" * (db.MAX_SYSTEM_PROMPT_CHARS + 1)}],
        "intake": {"instructions": "ok"},
    }
    problems = db.check_limits(bundle)
    assert any("system_prompt" in p for p in problems)


def test_check_limits_rifiuta_input_golden_troppo_lungo():
    bundle = {
        "golden": [{"input": "x" * (db.MAX_GOLDEN_INPUT_CHARS + 1)}],
        "roles": [],
        "intake": {"instructions": "ok"},
    }
    problems = db.check_limits(bundle)
    assert any("golden[0].input" in p for p in problems)


def test_check_limits_rifiuta_intake_troppo_lungo():
    bundle = {
        "golden": [],
        "roles": [],
        "intake": {"instructions": "x" * (db.MAX_INTAKE_CHARS + 1)},
    }
    problems = db.check_limits(bundle)
    assert any("intake.instructions" in p for p in problems)


def test_check_limits_entro_i_limiti_nessun_problema():
    bundle = {
        "golden": [{"input": "ok"}],
        "roles": [{"role": "pm", "system_prompt": "ok"}],
        "intake": {"instructions": "ok"},
    }
    assert db.check_limits(bundle) == []
