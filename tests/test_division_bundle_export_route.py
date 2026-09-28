"""`POST /api/division-bundles/{division}/export` (RFC-010 §4.2, T-010-OS):
riservato al proprietario, 404 su origine sconosciuta, 422 se il Gate
rifiuta, ogni esportazione riuscita nel registro firmato."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

from ryzhuk_os import division_bundle as db  # noqa: E402
from ryzhuk_os.contracts.common import utc_now  # noqa: E402


def _golden_file(tmp_path):
    path = Path(tmp_path) / "golden.jsonl"
    row = {
        "id": "g1",
        "role": "pm",
        "input": "Vorrei un sito e-commerce",
        "checks": [["e-commerce", "negozio online"]],
    }
    path.write_text(json.dumps(row), encoding="utf-8")
    return str(path)


def _body(tmp_path, *, division="sviluppo-web-t010", origin="web", **overrides):
    now = utc_now()
    payload = {
        "origin": origin,
        "version": "1.0.0",
        "models": {
            "pm": {"simple": "a/b", "medium": "a/b", "complex": "a/b"},
            "generator": {"simple": "a/b", "medium": "a/b", "complex": "a/b"},
            "critic": {"simple": "a/b", "medium": "a/b", "complex": "a/b"},
        },
        "evaluation": {
            "mean_score": 0.9,
            "case_count": 1,
            "model": "a/b",
            "evaluated_at": now,
        },
        "costs": [
            {"driver": "development", "median": 1.0, "p90": 2.0, "period": "2026-09", "samples": 10}
        ],
        "goldenPath": _golden_file(tmp_path),
        "intakeInstructions": "Chiedi tipo di sito e scadenza.",
        "approvalToken": {"id": "owner-1", "hash": "placeholder", "expiresAt": "2099-01-01T00:00:00Z"},
    }
    payload.update(overrides)
    return payload, division


class TestDivisionBundleExportRoute(ServerCase):
    def setUp(self):
        # Nessuna divisione reale nel dominio: il Gate legge i tetti di costo
        # da un file che in questo ambiente di prova non esiste nel repository
        # (`data/` e' ignorato da git) - un fixture minimo lo sostituisce solo
        # per la durata della prova, senza inventare numeri "veri" di prodotto.
        self._orig_ceilings_path = db.DEFAULT_CEILINGS_PATH
        ceilings_path = Path(self.token_dir) / f"unit_ceilings_{self._testMethodName}.json"
        ceilings_path.write_text(
            json.dumps({"ceilings": {"development": {"p90_max": 100.0}}}), encoding="utf-8"
        )
        db.DEFAULT_CEILINGS_PATH = ceilings_path
        self.addCleanup(self._restore_ceilings)

    def _restore_ceilings(self):
        db.DEFAULT_CEILINGS_PATH = self._orig_ceilings_path

    def _operator_session(self, username: str) -> str:
        self.server_module._ensure_admin()
        self.call(
            "POST", "/api/users", {"username": username, "password": "pw", "role": "operator"}
        )
        _status, body = self.call(
            "POST", "/api/login", {"username": username, "password": "pw"}, token=False
        )
        return body["token"]

    def test_non_proprietario_rifiutato(self):
        session = self._operator_session("op_export")
        payload, division = _body(self.token_dir)
        status, _body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload, token=session
        )
        self.assertEqual(status, 403)

    def test_origine_sconosciuta_404(self):
        payload, division = _body(self.token_dir, origin="ufficio-inesistente-xyz")
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 404)
        self.assertIn("ufficio-inesistente-xyz", body_resp["error"])

    def test_token_di_approvazione_per_un_altro_hash_422_con_motivi(self):
        payload, division = _body(self.token_dir)
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 422)
        self.assertIn("approval", body_resp["error"])

    def test_body_incompleto_400(self):
        payload, division = _body(self.token_dir)
        del payload["goldenPath"]
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 400)

    def test_export_riuscito_firmato_e_nel_registro(self):
        payload, division = _body(self.token_dir, division="sviluppo-web-t010-ok")
        # Prima chiamata "a vuoto" solo per farsi dire l'hash da approvare
        # (come fa `ryzhuk-os bundle preview`): senza approval valido il
        # Gate rifiuta comunque, ma il messaggio non porta l'hash - lo
        # calcoliamo qui con la stessa composizione della rotta.
        golden_path = payload["goldenPath"]
        roles = db.roles_from_office(db.Office.WEB, payload["models"])
        now = utc_now()

        import importlib.metadata as metadata
        import subprocess

        commit = (
            subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=str(db.ROOT),
                capture_output=True,
                text=True,
            ).stdout.strip()
            or "unknown"
        )
        try:
            os_version = metadata.version("ryzhuk-os")
        except Exception:  # noqa: BLE001
            os_version = self.server_module.__version__

        bundle = db.compose_bundle(
            division=division,
            version=payload["version"],
            origin_id="office-web",
            os_version=os_version,
            os_commit=commit,
            roles=roles,
            intake_instructions=payload["intakeInstructions"],
            golden_path=golden_path,
            evaluation=payload["evaluation"],
            costs=payload["costs"],
            created_at=now,
        )
        bundle["approved_by"] = "owner-1"
        bundle["approved_at"] = now
        content_hash = db.compute_content_hash(bundle)

        payload["now"] = now
        payload["approvalToken"] = {
            "id": "owner-1",
            "hash": content_hash,
            "expiresAt": "2099-01-01T00:00:00Z",
        }
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 200, body_resp)
        self.assertEqual(body_resp["contentHash"], content_hash)
        self.assertTrue(all(c["ok"] for c in body_resp["gate"].values()))

        ref = body_resp["auditRef"]
        rows = self.server_module.STORE.ledger.read(50)
        self.assertTrue(
            any(f"[{ref}]" in (row.get("detail") or "") for row in rows),
            "l'esportazione riuscita deve finire nel registro firmato",
        )
        out_path = Path(body_resp["outPath"])
        self.assertTrue(out_path.exists())
        out_path.unlink()


if __name__ == "__main__":
    unittest.main()
