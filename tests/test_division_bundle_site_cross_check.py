"""Vettore di prova comune T-030/T-031: firma di Ryzhuk OS, verifica del sito.

Genera un bundle con una coppia di chiavi di prova (mai una reale), lo firma
con `ryzhuk_os.division_bundle`, poi chiama lo script Node del sito
(`tests/fixtures/division_bundle_site_cross_check.ts`) che importa
`hash.ts`/`verify-signature.ts` del sito per verificarlo davvero. Salta (non
fallisce il gate) se `pnpm`/il repository del sito non sono disponibili in
questo ambiente.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from ryzhuk_os import division_bundle as db
from ryzhuk_os.contracts.work_order import Office
from ryzhuk_os.promotion import ApprovalToken

ROOT = Path(__file__).resolve().parents[1]
SITE_ROOT = ROOT.parent / "www.Ryzhuk Ai.net" / "ryzhukai_github" / "ryzhukai.net"
FIXTURE = ROOT / "tests" / "fixtures" / "division_bundle_site_cross_check.ts"


def _pnpm_available() -> bool:
    return shutil.which("pnpm") is not None and SITE_ROOT.exists()


@pytest.mark.skipif(not _pnpm_available(), reason="pnpm o repository del sito non disponibili")
def test_firma_di_ryzhuk_os_verificata_dal_sito(tmp_path):
    golden = tmp_path / "golden.jsonl"
    golden.write_text(
        json.dumps({"id": "g1", "role": "pm", "input": "ciao", "checks": [["ciao", "salve"]]}),
        encoding="utf-8",
    )
    ref = {
        "simple": "anthropic/claude-haiku-5",
        "medium": "anthropic/claude-sonnet-5",
        "complex": "anthropic/claude-opus-5",
    }
    kwargs = dict(
        division="sviluppo-web",
        version="1.0.0",
        origin_id="office-sviluppo-web",
        os_version="0.9.0",
        os_commit="deadbeef",
        roles=db.roles_from_office(Office.WEB, {"pm": ref, "generator": ref, "critic": ref}),
        intake_instructions="Chiedi tipo di sito.",
        golden_path=golden,
        evaluation={
            "mean_score": 0.9,
            "case_count": 1,
            "model": "anthropic/claude-sonnet-5",
            "evaluated_at": "2026-09-27T18:00:00Z",
        },
        costs=[
            {"driver": "development", "median": 1.0, "p90": 2.0, "period": "2026-09", "samples": 10}
        ],
        unit_ceilings=db.load_unit_ceilings(),
        vault_path=tmp_path / "vault.json",
    )
    now = "2026-09-28T09:00:00Z"
    bundle_no_hash = db.compose_bundle(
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
    bundle_no_hash["approved_by"] = "owner-test"
    bundle_no_hash["approved_at"] = now
    content_hash = db.compute_content_hash(bundle_no_hash)
    token = ApprovalToken(
        id="owner-test", artifact_hash=content_hash, expires_at="2099-01-01T00:00:00Z"
    )

    bundle, report = db.export_bundle(
        **kwargs, approval_token=token, now=now, out_path=tmp_path / "bundle.json"
    )
    assert report.passed

    _private_key, public_key = db.ensure_keypair(kwargs["vault_path"])
    pub_path = tmp_path / "public_key.pem"
    pub_path.write_text(db.public_key_pem(public_key), encoding="utf-8")

    result = subprocess.run(
        [
            "pnpm",
            "--filter",
            "api",
            "exec",
            "tsx",
            str(FIXTURE),
            str(tmp_path / "bundle.json"),
            str(pub_path),
        ],
        cwd=str(SITE_ROOT),
        capture_output=True,
        text=True,
        timeout=120,
        shell=True,
    )
    assert result.returncode == 0, f"stdout={result.stdout!r} stderr={result.stderr!r}"
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload["hashMatches"] is True
    assert payload["signatureValid"] is True
