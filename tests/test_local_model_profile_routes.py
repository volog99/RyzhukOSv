"""T-041a — rotte HTTP del pannello «Modelli locali» (RFC-011 §3.1-§3.4)
sopra l'archivio di `local_model_profile.py` (T-040): un test per requisito
del compito (permesso negato, 422, 409, diff senza salvare, rollback bit per
bit, prova rapida con Ollama finto e con Ollama spento -> 503)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

from ryzhuk_os import local_model_profile as lmp  # noqa: E402
from ryzhuk_os import providers  # noqa: E402


def _minimal_profile(**overrides) -> dict:
    data = {
        "ollama_tag": "qwen3.5:9b",
        "roles": {"assigned": ["general"]},
        "generation": {"temperature": 0.3, "num_ctx": 8192},
    }
    data.update(overrides)
    return data


class _FakeStream:
    """Un flusso Ollama finto (stessa forma di `test_local_model_profile.py`):
    una riga di contenuto, poi 'done' con i conteggi token."""

    def __init__(
        self, content: str = "ok", prompt_eval_count: int = 12, eval_count: int = 3
    ):
        self._lines = [
            json.dumps({"message": {"content": content}}),
            json.dumps(
                {
                    "done": True,
                    "prompt_eval_count": prompt_eval_count,
                    "eval_count": eval_count,
                }
            ),
        ]

    def __enter__(self):
        return iter(self._lines)

    def __exit__(self, *exc):
        return False


class LocalModelProfileRoutesCase(ServerCase):
    """Isola l'archivio dei profili (come `division_bundle.ROOT` per il
    bundle): ogni prova scrive sotto una cartella temporanea propria, mai
    nel repository vero."""

    def setUp(self):
        from ryzhuk_os import server as server_module

        self._orig_archive = lmp.DEFAULT_ARCHIVE_DIR
        self._orig_settings = lmp.DEFAULT_SERVER_SETTINGS_PATH
        tmp = Path(tempfile.mkdtemp())
        lmp.DEFAULT_ARCHIVE_DIR = tmp / "local_models"
        lmp.DEFAULT_SERVER_SETTINGS_PATH = (
            tmp / "local_models" / "_server_settings.json"
        )
        self.server_module = server_module
        self.addCleanup(self._restore)

    def _restore(self):
        lmp.DEFAULT_ARCHIVE_DIR = self._orig_archive
        lmp.DEFAULT_SERVER_SETTINGS_PATH = self._orig_settings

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

    def _crea_profilo(self, **overrides) -> dict:
        status, body = self.call(
            "PUT",
            "/api/local-model-profiles/qwen3-5-9b",
            {**_minimal_profile(**overrides), "revision": None},
        )
        self.assertEqual(status, 200, body)
        return body["profile"]


class TestPermessoNegato(LocalModelProfileRoutesCase):
    def test_operatore_non_vede_e_non_scrive(self):
        session = self._operator_session("op_lmp")
        for method, path, payload in (
            ("GET", "/api/local-model-profiles", None),
            ("GET", "/api/local-model-profiles/qwen3-5-9b", None),
            ("POST", "/api/local-model-profiles", {"ollamaTag": "x"}),
            ("PUT", "/api/local-model-profiles/qwen3-5-9b", {**_minimal_profile()}),
            (
                "POST",
                "/api/local-model-profiles/qwen3-5-9b/diff",
                {**_minimal_profile()},
            ),
            ("POST", "/api/local-model-profiles/qwen3-5-9b/rollback", {}),
            ("POST", "/api/local-model-profiles/qwen3-5-9b/quick-test", {}),
            ("GET", "/api/ollama-server-settings", None),
            ("PUT", "/api/ollama-server-settings", {}),
            ("POST", "/api/ollama-server-settings/apply", {}),
        ):
            with self.subTest(path=path):
                status, body = self.call(method, path, payload, token=session)
                self.assertEqual(status, 403, body)
                self.assertIn("proprietario", body["error"])


class TestElencoECreazione(LocalModelProfileRoutesCase):
    def test_modello_installato_senza_profilo_marcato_e_creazione(self):
        with mock.patch.object(
            providers,
            "installed_models_detailed",
            return_value=[{"name": "qwen3.5:9b", "size": 6_100_000_000}],
        ):
            status, body = self.call("GET", "/api/local-model-profiles")
            self.assertEqual(status, 200, body)
            self.assertEqual(body["profiles"], [])
            self.assertEqual(len(body["unprofiled"]), 1)
            self.assertEqual(body["unprofiled"][0]["ollamaTag"], "qwen3.5:9b")
            self.assertFalse(body["unprofiled"][0]["profiled"])

            status, body = self.call(
                "POST", "/api/local-model-profiles", {"ollamaTag": "qwen3.5:9b"}
            )
            self.assertEqual(status, 200, body)
            self.assertEqual(body["profile"]["id"], "qwen3.5-9b")
            self.assertEqual(body["profile"]["revision"], 1)

            # idempotenza attesa: un secondo tentativo sullo stesso tag e' un
            # conflitto
            status, body = self.call(
                "POST", "/api/local-model-profiles", {"ollamaTag": "qwen3.5:9b"}
            )
            self.assertEqual(status, 409, body)

            status, body = self.call("GET", "/api/local-model-profiles")
            self.assertEqual(status, 200, body)
            self.assertEqual(len(body["profiles"]), 1)
            self.assertEqual(body["unprofiled"], [])


class TestValidazione422(LocalModelProfileRoutesCase):
    def test_campo_fuori_schema_422_con_errori_leggibili(self):
        status, body = self.call(
            "PUT",
            "/api/local-model-profiles/qwen3-5-9b",
            {**_minimal_profile(generation={"temperature": 5.0}), "revision": None},
        )
        self.assertEqual(status, 422, body)
        self.assertIn("generation", body["error"])
        self.assertIn("temperature", body["error"])

    def test_diff_su_profilo_non_valido_422(self):
        status, body = self.call(
            "POST",
            "/api/local-model-profiles/qwen3-5-9b/diff",
            {**_minimal_profile(generation={"temperature": -1}), "revision": None},
        )
        self.assertEqual(status, 422, body)


class TestDiffSenzaSalvare(LocalModelProfileRoutesCase):
    def test_diff_mostra_la_differenza_e_non_tocca_larchivio(self):
        creato = self._crea_profilo()
        status, body = self.call(
            "POST",
            "/api/local-model-profiles/qwen3-5-9b/diff",
            _minimal_profile(generation={"temperature": 0.9, "num_ctx": 8192}),
        )
        self.assertEqual(status, 200, body)
        percorsi = {c["path"] for c in body["diff"]}
        self.assertIn("generation.temperature", percorsi)
        self.assertEqual(body["currentRevision"], creato["revision"])

        # nessun salvataggio: l'archivio resta alla revisione di prima
        status, body = self.call("GET", "/api/local-model-profiles/qwen3-5-9b")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["profile"]["revision"], 1)
        self.assertEqual(body["profile"]["generation"]["temperature"], 0.3)


class TestConflittoRevisione409(LocalModelProfileRoutesCase):
    def test_revisione_superata_rifiutata(self):
        creato = self._crea_profilo()
        # "un altro pannello" salva nel frattempo: revisione 1 -> 2
        status, _body = self.call(
            "PUT",
            "/api/local-model-profiles/qwen3-5-9b",
            {
                **_minimal_profile(generation={"temperature": 0.5, "num_ctx": 8192}),
                "revision": 1,
            },
        )
        self.assertEqual(status, 200)

        # il primo pannello, ancora sulla revisione 1, prova a salvare
        status, body = self.call(
            "PUT",
            "/api/local-model-profiles/qwen3-5-9b",
            {
                **_minimal_profile(generation={"temperature": 0.1, "num_ctx": 8192}),
                "revision": creato["revision"],
            },
        )
        self.assertEqual(status, 409, body)
        self.assertEqual(body["currentRevision"], 2)
        self.assertEqual(body["current"]["generation"]["temperature"], 0.5)

        # il valore sul server resta quello del salvataggio riuscito, non
        # sovrascritto
        status, body = self.call("GET", "/api/local-model-profiles/qwen3-5-9b")
        self.assertEqual(body["profile"]["generation"]["temperature"], 0.5)


class TestRollbackBitPerBit(LocalModelProfileRoutesCase):
    def test_ritorna_identico_alla_revisione_precedente(self):
        rev1 = self._crea_profilo()
        status, body = self.call(
            "PUT",
            "/api/local-model-profiles/qwen3-5-9b",
            {
                **_minimal_profile(
                    license="MIT", generation={"temperature": 0.9, "num_ctx": 4096}
                ),
                "revision": 1,
            },
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(body["profile"]["revision"], 2)

        status, body = self.call(
            "POST", "/api/local-model-profiles/qwen3-5-9b/rollback", {"toRevision": 1}
        )
        self.assertEqual(status, 200, body)
        # bit per bit: identico alla snapshot originale
        self.assertEqual(body["profile"], rev1)

        status, body = self.call("GET", "/api/local-model-profiles/qwen3-5-9b")
        self.assertEqual(body["profile"], rev1)

    def test_revisione_sconosciuta_404(self):
        self._crea_profilo()
        status, body = self.call(
            "POST", "/api/local-model-profiles/qwen3-5-9b/rollback", {"toRevision": 99}
        )
        self.assertEqual(status, 404, body)

    def test_profilo_sconosciuto_404(self):
        status, body = self.call(
            "POST", "/api/local-model-profiles/mai-esistito/rollback", {}
        )
        self.assertEqual(status, 404, body)


class TestProvaRapida(LocalModelProfileRoutesCase):
    def test_ollama_finto_risponde_con_tempo_e_token(self):
        self._crea_profilo()
        with mock.patch.object(providers, "_open") as fake_open:
            fake_open.return_value = _FakeStream(
                content="operativo", prompt_eval_count=55, eval_count=9
            )
            status, body = self.call(
                "POST",
                "/api/local-model-profiles/qwen3-5-9b/quick-test",
                {"prompt": "ciao"},
            )
        self.assertEqual(status, 200, body)
        self.assertEqual(body["response"], "operativo")
        self.assertEqual(body["tokensIn"], 55)
        self.assertEqual(body["tokensOut"], 9)
        self.assertIn("elapsedMs", body)
        self.assertEqual(fake_open.call_count, 1)
        _url, payload, _headers = fake_open.call_args[0]
        self.assertEqual(payload["model"], "qwen3.5:9b")
        self.assertEqual(payload["options"]["num_ctx"], 8192)

    def test_ollama_spento_503_mai_un_crash(self):
        self._crea_profilo()
        with mock.patch.object(providers, "_open") as fake_open:
            fake_open.side_effect = providers.ProviderError(
                "http://localhost:11434/api/chat non raggiungibile", retryable=True
            )
            status, body = self.call(
                "POST", "/api/local-model-profiles/qwen3-5-9b/quick-test", {}
            )
        self.assertEqual(status, 503, body)
        self.assertIn("error", body)

    def test_profilo_sconosciuto_503_senza_chiamare_ollama(self):
        with mock.patch.object(providers, "_open") as fake_open:
            status, body = self.call(
                "POST", "/api/local-model-profiles/non-esiste/quick-test", {}
            )
        self.assertEqual(status, 503, body)
        fake_open.assert_not_called()


class TestImpostazioniServer(LocalModelProfileRoutesCase):
    def test_lettura_scrittura_applica_e_conflitto(self):
        status, body = self.call("GET", "/api/ollama-server-settings")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["settings"]["vram_total_gb"], 8)

        status, body = self.call(
            "PUT",
            "/api/ollama-server-settings",
            {"vram_total_gb": 8, "vram_margin_gb": 1.0, "max_loaded_models": 2},
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(body["settings"]["revision"], 1)
        self.assertEqual(body["settings"]["vram_margin_gb"], 1.0)
        self.assertIn("riavviato", body["instructions"])

        # revisione superata -> 409
        status, body = self.call(
            "PUT",
            "/api/ollama-server-settings",
            {"vram_total_gb": 8, "vram_margin_gb": 2.0, "revision": 0},
        )
        self.assertEqual(status, 409, body)
        self.assertEqual(body["currentRevision"], 1)

        status, body = self.call("POST", "/api/ollama-server-settings/apply", {})
        self.assertEqual(status, 200, body)
        self.assertTrue(body["registered"])
        rows = self.server_module.STORE.ledger.read(20)
        self.assertTrue(
            any(
                r.get("action") == "ollama_server_settings.apply_requested"
                for r in rows
            )
        )


if __name__ == "__main__":
    unittest.main()
