"""`POST /api/division-bundles/{division}/export` (RFC-010 §4.2, T-010-OS):
riservato al proprietario, 404 su origine sconosciuta, 422 se il Gate
rifiuta, ogni esportazione riuscita nel registro firmato. Dopo la revisione
di sicurezza indipendente: OS-4 (isolamento dai percorsi reali), OS-5
(scadenza sull'orologio reale, now/expiresAt limitati, approved_by
dall'utente autenticato), OS-6 (scrittura atomica, pulizia se la
registrazione fallisce), OS-7 (goldenPath confinato dentro ROOT)."""

from __future__ import annotations

import datetime
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

from ryzhuk_os import division_bundle as db  # noqa: E402
from ryzhuk_os.contracts.common import utc_now  # noqa: E402


def _iso_offset(seconds: float) -> str:
    return (
        (
            datetime.datetime.now(datetime.timezone.utc)
            + datetime.timedelta(seconds=seconds)
        )
        .isoformat()
        .replace("+00:00", "Z")
    )


def _golden_file(root: Path):
    path = root / "golden.jsonl"
    row = {
        "id": "g1",
        "role": "pm",
        "input": "Vorrei un sito e-commerce",
        "checks": [["e-commerce", "negozio online"]],
    }
    path.write_text(json.dumps(row), encoding="utf-8")
    return str(path)


def _body(root: Path, *, division="sviluppo-web-t010", origin="web", **overrides):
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
            {
                "driver": "development",
                "median": 1.0,
                "p90": 2.0,
                "period": "2026-09",
                "samples": 10,
            }
        ],
        "goldenPath": _golden_file(root),
        "intakeInstructions": "Chiedi tipo di sito e scadenza.",
        "approvalToken": {"hash": "placeholder", "expiresAt": _iso_offset(3600)},
    }
    payload.update(overrides)
    return payload, division


class TestDivisionBundleExportRoute(ServerCase):
    def setUp(self):
        # OS-4: nessuna prova di questa classe tocca il repository reale -
        # ROOT (quindi anche la cartella di esportazione E il confine di
        # goldenPath, OS-7), VAULT_PATH e la posizione della chiave di
        # riserva finiscono tutti dentro una cartella temporanea per prova.
        self._orig_root = db.ROOT
        self._orig_vault_path = db.VAULT_PATH
        self.fake_root = Path(self.token_dir) / f"root_{self._testMethodName}"
        self.fake_root.mkdir(parents=True, exist_ok=True)
        db.ROOT = self.fake_root
        db.VAULT_PATH = self.fake_root / "data" / "division_bundle_vault.json"
        self._orig_xdg = self.env_get("XDG_CONFIG_HOME")
        import os as _os

        _os.environ["XDG_CONFIG_HOME"] = str(self.fake_root / "cfg")
        self.addCleanup(self._restore_paths)

        # Nessuna divisione reale nel dominio: il Gate legge i tetti di costo
        # da un file che in questo ambiente di prova non esiste nel repository
        # (`data/` e' ignorato da git) - un fixture minimo lo sostituisce solo
        # per la durata della prova, senza inventare numeri "veri" di prodotto.
        self._orig_ceilings_path = db.DEFAULT_CEILINGS_PATH
        ceilings_path = self.fake_root / "unit_ceilings.json"
        ceilings_path.write_text(
            json.dumps({"ceilings": {"development": {"p90_max": 100.0}}}),
            encoding="utf-8",
        )
        db.DEFAULT_CEILINGS_PATH = ceilings_path

    @staticmethod
    def env_get(name):
        import os as _os

        return _os.environ.get(name)

    def _restore_paths(self):
        import os as _os

        db.ROOT = self._orig_root
        db.VAULT_PATH = self._orig_vault_path
        db.DEFAULT_CEILINGS_PATH = self._orig_ceilings_path
        if self._orig_xdg is None:
            _os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            _os.environ["XDG_CONFIG_HOME"] = self._orig_xdg

    def _operator_session(self, username: str) -> str:
        self.server_module._ensure_admin()
        self.call(
            "POST",
            "/api/users",
            {"username": username, "password": "pw", "role": "operator"},
        )
        _status, body = self.call(
            "POST", "/api/login", {"username": username, "password": "pw"}, token=False
        )
        return body["token"]

    def _signed_payload(self, division: str, **overrides):
        """Corpo con un `approvalToken.hash` che il Gate accetta davvero
        (stessa composizione della rotta): serve alle prove che devono
        arrivare fino al Gate/registrazione, non fermarsi prima."""
        payload, _division = _body(self.fake_root, division=division, **overrides)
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
            golden_path=payload["goldenPath"],
            evaluation=payload["evaluation"],
            costs=payload["costs"],
            created_at=now,
        )
        bundle["approved_by"] = "admin"  # sempre l'utente autenticato, OS-5
        bundle["approved_at"] = now
        content_hash = db.compute_content_hash(bundle)
        payload["now"] = now
        payload["approvalToken"] = {
            "hash": content_hash,
            "expiresAt": _iso_offset(3600),
        }
        return payload

    # ----------------------------------------------------------- base

    def test_non_proprietario_rifiutato(self):
        session = self._operator_session("op_export")
        payload, division = _body(self.fake_root)
        status, _body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload, token=session
        )
        self.assertEqual(status, 403)

    def test_origine_sconosciuta_404(self):
        payload, division = _body(self.fake_root, origin="ufficio-inesistente-xyz")
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 404)
        self.assertIn("ufficio-inesistente-xyz", body_resp["error"])

    def test_token_di_approvazione_per_un_altro_hash_422_con_motivi(self):
        payload, division = _body(self.fake_root)
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 422)
        self.assertIn("approval", body_resp["error"])

    def test_body_incompleto_400(self):
        payload, division = _body(self.fake_root)
        del payload["goldenPath"]
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 400)

    # ----------------------------------------------------------- OS-5

    def test_now_troppo_distante_dallorologio_400(self):
        payload, division = _body(self.fake_root)
        payload["now"] = _iso_offset(-3600)  # un'ora nel passato
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 400)
        self.assertIn("now", body_resp["error"])

    def test_expires_at_oltre_24_ore_400(self):
        payload, division = _body(self.fake_root)
        payload["approvalToken"]["expiresAt"] = _iso_offset(25 * 3600)
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 400)
        self.assertIn("expiresAt", body_resp["error"])

    def test_expires_at_passato_e_now_passato_422(self):
        payload, division = _body(self.fake_root)
        # scaduto un minuto fa
        payload["approvalToken"]["expiresAt"] = _iso_offset(-60)
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 422, body_resp)
        self.assertIn("scadut", body_resp["error"])

    def test_approved_by_e_lutente_della_sessione_non_il_corpo(self):
        division = "sviluppo-web-t010-approver"
        payload = self._signed_payload(division)
        # ignorato dalla rotta
        payload["approvalToken"]["id"] = "qualcun-altro"
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 200, body_resp)
        self.assertEqual(body_resp["approvedBy"], "admin")
        self.assertEqual(body_resp["bundle"]["approved_by"], "admin")

    # ----------------------------------------------------------- OS-7

    def test_golden_path_fuori_da_root_400(self):
        payload, division = _body(self.fake_root)
        payload["goldenPath"] = "/etc/passwd"
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 400)
        self.assertIn("goldenPath", body_resp["error"])

    def test_golden_path_con_attraversamento_400(self):
        payload, division = _body(self.fake_root)
        payload["goldenPath"] = "../../../../etc/passwd"
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 400)

    # ----------------------------------------------------------- OS-6

    def test_registrazione_fallita_rimuove_il_file_esportato(self):
        division = "sviluppo-web-t010-reg-fail"
        payload = self._signed_payload(division)

        original_register = self.server_module.division_bundle.register_bundle

        def boom(*_args, **_kwargs):
            raise RuntimeError("simulato: contract_store non disponibile")

        self.server_module.division_bundle.register_bundle = boom
        try:
            status, body_resp = self.call(
                "POST", f"/api/division-bundles/{division}/export", payload
            )
        finally:
            self.server_module.division_bundle.register_bundle = original_register

        self.assertEqual(status, 500, body_resp)
        out_path = (
            self.fake_root
            / "data"
            / "division_bundle_exports"
            / f"{division}@1.0.0.json"
        )
        self.assertFalse(
            out_path.exists(),
            "il file esportato non deve sopravvivere a una registrazione fallita",
        )

    def test_export_riuscito_firmato_scrittura_atomica_e_nel_registro(self):
        division = "sviluppo-web-t010-ok"
        payload = self._signed_payload(division)
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", payload
        )
        self.assertEqual(status, 200, body_resp)
        self.assertTrue(all(c["ok"] for c in body_resp["gate"].values()))

        ref = body_resp["auditRef"]
        rows = self.server_module.STORE.ledger.read(50)
        matching = [row for row in rows if f"[{ref}]" in (row.get("detail") or "")]
        self.assertTrue(
            matching, "l'esportazione riuscita deve finire nel registro firmato"
        )
        # OS-6: attore reale, non "operatore"
        self.assertIn("utente=admin", matching[0]["detail"])

        out_path = Path(body_resp["outPath"])
        self.assertTrue(out_path.exists())
        # su Windows i permessi POSIX non esistono (ACL del profilo)
        if os.name != "nt":
            mode = out_path.stat().st_mode & 0o777
            # OS-2: scrittura atomica con permessi stretti
            self.assertEqual(mode, 0o600)


class TestDivisionBundlePreviewRoute(TestDivisionBundleExportRoute):
    """`POST /api/division-bundles/{division}/preview` (T-BUNDLE-UI-OS): stessa
    isolazione (ROOT/VAULT_PATH/tetti fittizi) della rotta export - eredita
    `setUp`/`_restore_paths`/`_operator_session`/`_signed_payload` da
    `TestDivisionBundleExportRoute` invece di ripeterli."""

    def test_non_proprietario_rifiutato(self):
        session = self._operator_session("op_preview")
        payload, division = _body(self.fake_root)
        status, _body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/preview", payload, token=session
        )
        self.assertEqual(status, 403)

    def test_corpo_non_valido_400(self):
        payload, division = _body(self.fake_root)
        del payload["goldenPath"]
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/preview", payload
        )
        self.assertEqual(status, 400)

    def test_origine_sconosciuta_404(self):
        payload, division = _body(self.fake_root, origin="ufficio-inesistente-xyz")
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/preview", payload
        )
        self.assertEqual(status, 404)
        self.assertIn("ufficio-inesistente-xyz", body_resp["error"])

    def test_hash_uguale_a_quello_che_export_accetta_e_nessun_file_scritto(self):
        division = "sviluppo-web-t010-preview-hash"
        payload, _division = _body(self.fake_root, division=division)
        del payload["approvalToken"]  # l'anteprima non ne richiede uno

        status, preview_resp = self.call(
            "POST", f"/api/division-bundles/{division}/preview", payload
        )
        self.assertEqual(status, 200, preview_resp)
        self.assertIsNone(preview_resp["checks"]["approval"]["ok"])
        self.assertTrue(preview_resp["readyToApprove"], preview_resp)
        self.assertTrue(
            all(
                c["ok"]
                for name, c in preview_resp["checks"].items()
                if name != "approval"
            )
        )

        # Nessun file ne' cartella di esportazione creati dall'anteprima.
        out_dir = self.fake_root / "data" / "division_bundle_exports"
        self.assertFalse(out_dir.exists())

        # La stessa `now` congelata dall'anteprima, rimandata all'export col
        # relativo hash come `approvalToken.hash`, produce l'export riuscito.
        export_payload = dict(payload)
        export_payload["now"] = preview_resp["now"]
        export_payload["approvalToken"] = {
            "hash": preview_resp["contentHash"],
            "expiresAt": _iso_offset(3600),
        }
        status, export_resp = self.call(
            "POST", f"/api/division-bundles/{division}/export", export_payload
        )
        self.assertEqual(status, 200, export_resp)
        self.assertEqual(export_resp["contentHash"], preview_resp["contentHash"])
        self.assertTrue((self.fake_root / "data" / "division_bundle_exports").exists())

    def test_punteggio_sotto_soglia_non_pronto_ma_200(self):
        """Un'anteprima con un controllo del Gate fallito (non l'approvazione)
        resta un 200 con `readyToApprove: false`, cosi' l'utente vede perche'
        - non un 422 che nasconderebbe l'esito degli altri controlli."""
        division = "sviluppo-web-t010-preview-basso"
        payload, _division = _body(
            self.fake_root,
            division=division,
            evaluation={
                "mean_score": 0.1,
                "case_count": 1,
                "model": "a/b",
                "evaluated_at": utc_now(),
            },
        )
        del payload["approvalToken"]
        status, body_resp = self.call(
            "POST", f"/api/division-bundles/{division}/preview", payload
        )
        self.assertEqual(status, 200, body_resp)
        self.assertFalse(body_resp["checks"]["golden"]["ok"])
        self.assertFalse(body_resp["readyToApprove"])


if __name__ == "__main__":
    unittest.main()
