"""T-040 — un test per ciascun criterio di accettazione del contratto
(`docs/10_NEXT_TASKS_FOR_CLINE.md`, sezione T-040; RFC-011 §3.1, §3.2, §3.4)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ryzhuk_os import local_model_profile as lmp
from ryzhuk_os import providers
from ryzhuk_os.store import Store


def _dest() -> Path:
    return Path(tempfile.mkdtemp()) / "local_models"


def _store() -> Store:
    return Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")


def _minimal_profile(**overrides) -> dict:
    data = {
        "id": "qwen3-5-9b",
        "ollama_tag": "qwen3.5:9b",
        "roles": {"assigned": ["general"]},
        "generation": {
            "temperature": 0.3,
            "top_p": 0.8,
            "num_ctx": 32000,
            "num_predict": 512,
            "seed": 7,
            "stop": ["FINE"],
            "think": False,
            "format": "text",
        },
        "limits": {"keep_alive": "10m"},
    }
    data.update(overrides)
    return data


class _FakeStream:
    """Un flusso Ollama finto: una riga 'done' con prompt_eval_count."""

    def __init__(self, prompt_eval_count: int) -> None:
        self._lines = [
            json.dumps({"message": {"content": "ok"}}),
            json.dumps(
                {
                    "done": True,
                    "prompt_eval_count": prompt_eval_count,
                    "eval_count": 3,
                }
            ),
        ]

    def __enter__(self):
        return iter(self._lines)

    def __exit__(self, *exc):
        return False


class TestCriterio1CampiApplicatiNellaRichiesta(unittest.TestCase):
    """1. Ogni campo del profilo applicato e' verificabile nella richiesta
    effettiva a Ollama (mock/spy sulla chiamata)."""

    def test_every_generation_field_reaches_the_actual_ollama_payload(self):
        dest = _dest()
        lmp.save_profile(_minimal_profile(), dest_dir=dest)
        with (
            mock.patch(
                "ryzhuk_os.providers.local_model_profile.DEFAULT_ARCHIVE_DIR", dest
            ),
            mock.patch.object(providers, "_open") as fake_open,
        ):
            fake_open.return_value = _FakeStream(prompt_eval_count=100)
            providers.run(
                {"kind": "api", "provider": "ollama", "model": "qwen3.5:9b"},
                "",
                "sistema",
                [{"role": "user", "content": "ciao"}],
                lambda *_: None,
            )
        self.assertEqual(fake_open.call_count, 1)
        _, payload, _headers = fake_open.call_args[0]
        options = payload["options"]
        self.assertEqual(options["temperature"], 0.3)
        self.assertEqual(options["top_p"], 0.8)
        self.assertEqual(options["num_ctx"], 32000)
        self.assertEqual(options["num_predict"], 512)
        self.assertEqual(options["seed"], 7)
        self.assertEqual(options["stop"], ["FINE"])
        self.assertEqual(payload["think"], False)
        self.assertEqual(payload["keep_alive"], "10m")
        # "text" = nessun vincolo, non si manda
        self.assertNotIn("format", payload)


class TestCriterio2ContestoLungoNonTroncato(unittest.TestCase):
    """2. Un prompt che eccede il contesto predefinito del server, con
    `num_ctx` esplicito del profilo, non viene troncato in silenzio —
    verificato con `prompt_eval_count` nella risposta di Ollama."""

    def test_num_ctx_is_explicit_and_bigger_than_the_server_default(self):
        dest = _dest()
        # il "contesto predefinito del server" (piccolo)
        server_default_ctx = 2048
        lmp.save_profile(
            _minimal_profile(
                generation={**_minimal_profile()["generation"], "num_ctx": 65536}
            ),
            dest_dir=dest,
        )
        with (
            mock.patch(
                "ryzhuk_os.providers.local_model_profile.DEFAULT_ARCHIVE_DIR", dest
            ),
            mock.patch.object(providers, "_open") as fake_open,
        ):
            fake_open.return_value = _FakeStream(prompt_eval_count=40000)
            result = providers.run(
                {"kind": "api", "provider": "ollama", "model": "qwen3.5:9b"},
                "",
                "",
                [{"role": "user", "content": "x" * 100}],
                lambda *_: None,
            )
        _, payload, _headers = fake_open.call_args[0]
        # mai assente (requisito 7)
        self.assertIn("num_ctx", payload["options"])
        self.assertGreater(payload["options"]["num_ctx"], server_default_ctx)
        self.assertEqual(payload["options"]["num_ctx"], 65536)
        # prompt_eval_count riflette l'intero prompt, non troncato al default
        # del server
        self.assertEqual(result["tokensIn"], 40000)

    def test_missing_profile_still_sends_num_ctx_from_contract_default(self):
        dest = _dest()  # archivio vuoto: nessun profilo per questo modello
        with (
            mock.patch(
                "ryzhuk_os.providers.local_model_profile.DEFAULT_ARCHIVE_DIR", dest
            ),
            mock.patch.object(providers, "_open") as fake_open,
        ):
            fake_open.return_value = _FakeStream(prompt_eval_count=10)
            providers.run(
                {
                    "kind": "api",
                    "provider": "ollama",
                    "model": "un-modello-senza-profilo",
                },
                "",
                "",
                [{"role": "user", "content": "ciao"}],
                lambda *_: None,
            )
        _, payload, _headers = fake_open.call_args[0]
        self.assertIn("num_ctx", payload["options"])
        self.assertEqual(
            payload["options"]["num_ctx"],
            lmp.contract_defaults()["generation"]["num_ctx"],
        )


class TestCriterio3Precedenza(unittest.TestCase):
    """3. Precedenza: profilo < regole del ruolo < Behavior Profile del
    task (un test per livello: profilo, poi ruolo, poi task)."""

    def test_level_profile_sets_the_ceiling_when_nothing_more_specific_does(self):
        resolved = lmp.resolve_request_params({"limits": {"max_output_tokens": 4096}})
        self.assertEqual(resolved["parameters"]["max_output_tokens"], 4096)
        self.assertEqual(resolved["origins"]["max_output_tokens"], "profile")

    def test_level_role_can_tighten_but_role_cannot_loosen_profiles_ceiling(self):
        looser_role = lmp.resolve_request_params(
            {"limits": {"max_output_tokens": 4096}},
            role_rules={"max_output_tokens": 8192},
        )
        self.assertEqual(looser_role["parameters"]["max_output_tokens"], 4096)
        self.assertEqual(looser_role["origins"]["max_output_tokens"], "profile")
        tighter_role = lmp.resolve_request_params(
            {"limits": {"max_output_tokens": 4096}},
            role_rules={"max_output_tokens": 2048},
        )
        self.assertEqual(tighter_role["parameters"]["max_output_tokens"], 2048)
        self.assertEqual(tighter_role["origins"]["max_output_tokens"], "role")

    def test_level_task_behavior_profile_can_tighten_but_not_loosen_the_role(self):
        profile = {"limits": {"max_output_tokens": 4096}}
        role_rules = {"max_output_tokens": 2048}
        looser_task = lmp.resolve_request_params(
            profile, role_rules=role_rules, task_behavior={"max_output_tokens": 8192}
        )
        self.assertEqual(looser_task["parameters"]["max_output_tokens"], 2048)
        self.assertEqual(looser_task["origins"]["max_output_tokens"], "role")
        tighter_task = lmp.resolve_request_params(
            profile, role_rules=role_rules, task_behavior={"max_output_tokens": 512}
        )
        self.assertEqual(tighter_task["parameters"]["max_output_tokens"], 512)
        self.assertEqual(tighter_task["origins"]["max_output_tokens"], "task")

    def test_override_field_lets_the_most_specific_level_win_without_restriction(self):
        # `think` non e' un tetto: il livello piu' specifico che lo definisce vince.
        resolved = lmp.resolve_request_params(
            {"generation": {"think": False}},
            role_rules={"think": True},
            task_behavior=None,
        )
        self.assertEqual(resolved["parameters"]["think"], True)
        self.assertEqual(resolved["origins"]["think"], "role")


class TestCriterio4MigrazioneIdempotente(unittest.TestCase):
    """4. `local_models.json` esistente produce esattamente un profilo per
    `qwen3.5:9b`, idempotente."""

    def test_migration_produces_exactly_one_profile_for_qwen35(self):
        tmp = Path(tempfile.mkdtemp())
        source = tmp / "local_models.json"
        source.write_text(
            json.dumps(
                {
                    "qwen3.5:9b": [
                        "balanced-general",
                        "italian",
                        "summarization",
                        "classification",
                        "coding-light",
                    ]
                }
            ),
            encoding="utf-8",
        )
        dest = tmp / "local_models"
        created = lmp.migrate_local_models_json(source_path=source, dest_dir=dest)
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0]["ollama_tag"], "qwen3.5:9b")
        self.assertIn("general", created[0]["roles"]["assigned"])
        # coding-light -> ruolo code
        self.assertIn("code", created[0]["roles"]["assigned"])
        self.assertFalse(lmp.validate_profile(created[0]))
        profiles = [p for p in lmp.list_profiles(dest)]
        self.assertEqual(len(profiles), 1)

    def test_running_migration_twice_does_not_duplicate_or_bump_revision(self):
        tmp = Path(tempfile.mkdtemp())
        source = tmp / "local_models.json"
        source.write_text(
            json.dumps({"qwen3.5:9b": ["balanced-general"]}), encoding="utf-8"
        )
        dest = tmp / "local_models"
        first = lmp.migrate_local_models_json(source_path=source, dest_dir=dest)
        second = lmp.migrate_local_models_json(source_path=source, dest_dir=dest)
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])  # idempotente: nulla ricreato
        self.assertEqual(lmp.get_profile(first[0]["id"], dest)["revision"], 1)


class TestCriterio5RitornoIndietroBitPerBit(unittest.TestCase):
    """5. Una modifica applicata e poi annullata riporta il profilo bit per
    bit alla versione precedente."""

    def test_rollback_restores_the_exact_previous_content(self):
        dest = _dest()
        store = _store()
        before = lmp.save_profile(
            _minimal_profile(), dest_dir=dest, store=store, why="creazione"
        )
        changed = dict(_minimal_profile())
        changed["generation"] = {
            **changed["generation"],
            "temperature": 0.9,
            "num_ctx": 4096,
        }
        lmp.save_profile(
            changed, dest_dir=dest, store=store, why="prova con temperatura alta"
        )
        restored = lmp.rollback_profile(
            "qwen3-5-9b", dest_dir=dest, store=store, why="non serviva"
        )
        self.assertEqual(restored, before)  # bit per bit, non solo "simile"
        self.assertEqual(lmp.get_profile("qwen3-5-9b", dest), before)


class TestCriterio6RegistroFirmato(unittest.TestCase):
    """6. Ogni modifica produce una voce verificabile nel registro firmato
    (riuso di `ledger.py`, non un nuovo file) e un evento verificabile
    (riuso di `contracts/events.py` via `ContractRepository`)."""

    def test_save_writes_a_verifiable_ledger_row_and_a_domain_event(self):
        dest = _dest()
        store = _store()
        lmp.save_profile(
            _minimal_profile(), dest_dir=dest, store=store, actor="proprietario"
        )
        rows = store.ledger.read(limit=5)
        self.assertTrue(rows)
        self.assertEqual(rows[0]["action"], "local_model_profile.saved")
        self.assertEqual(rows[0]["actor"], "proprietario")
        verification = store.ledger.verify()
        self.assertTrue(verification["ok"], verification.get("why"))

        events = store.contracts.events(correlation_id="qwen3-5-9b")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, "rz.event.local_model_profile_changed")
        self.assertEqual(events[0].data["profileId"], "qwen3-5-9b")
        self.assertTrue(events[0].data["diff"])  # la differenza c'e' davvero

    def test_rollback_also_writes_a_verifiable_ledger_row(self):
        dest = _dest()
        store = _store()
        lmp.save_profile(_minimal_profile(), dest_dir=dest, store=store)
        changed = dict(_minimal_profile())
        changed["generation"] = {**changed["generation"], "temperature": 0.9}
        lmp.save_profile(changed, dest_dir=dest, store=store)
        lmp.rollback_profile(
            "qwen3-5-9b", dest_dir=dest, store=store, actor="proprietario"
        )
        rows = store.ledger.read(limit=5)
        self.assertEqual(rows[0]["action"], "local_model_profile.rollback")
        self.assertTrue(store.ledger.verify()["ok"])


_SITE_EXAMPLES_DIR = Path("/home/claude/ryzhukai.net/docs/contracts/examples")


@unittest.skipUnless(
    _SITE_EXAMPLES_DIR.exists(),
    "esempi canonici nel repository del sito non presenti su questa macchina",
)
class TestSchemaValidazione(unittest.TestCase):
    """Requisito 1 del contratto: un esempio valido e almeno due non validi.

    Gli esempi canonici vivono nel repository del sito
    (`ryzhukai.net/docs/contracts/examples/`, non nel worktree di RyzhukOS:
    T-040 non fa commit li'), percorso fisso di questa macchina di sviluppo.
    """

    def test_valid_example_passes(self):
        example = json.loads(
            (_SITE_EXAMPLES_DIR / "local-model-profile.example.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(lmp.validate_profile(example), [])

    def test_invalid_examples_fail(self):
        for name in (
            "local-model-profile.example.invalid-missing-required.json",
            "local-model-profile.example.invalid-bad-values.json",
        ):
            example = json.loads(
                (_SITE_EXAMPLES_DIR / name).read_text(encoding="utf-8")
            )
            self.assertTrue(lmp.validate_profile(example), name)

    def test_server_settings_example_is_valid(self):
        example = json.loads(
            (_SITE_EXAMPLES_DIR / "ollama-server-settings.example.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(lmp.validate_server_settings(example), [])


class TestImpostazioniServer(unittest.TestCase):
    """Requisito 2: schema + archivio per `rz.data.ollama_server_settings` 1.0."""

    def test_save_and_read_roundtrip_with_adr096_defaults(self):
        path = Path(tempfile.mkdtemp()) / "settings.json"
        saved = lmp.save_server_settings({"vram_total_gb": 8}, path=path)
        # ADR-096: margine predefinito 0,5 GB
        self.assertEqual(saved["vram_margin_gb"], 0.5)
        self.assertEqual(saved["max_loaded_models"], 2)
        reread = lmp.get_server_settings(path)
        self.assertEqual(reread, saved)


if __name__ == "__main__":
    unittest.main()


def test_archive_paths_do_not_depend_on_the_working_directory():
    # Ryzhuk OS puo' partire da una cartella diversa dalla radice del progetto:
    # l'archivio dei profili e il vecchio local_models.json vanno trovati lo
    # stesso.
    from ryzhuk_os import local_model_profile as lmp

    assert lmp.DEFAULT_ARCHIVE_DIR.is_absolute()
    assert lmp.LEGACY_CAPABILITIES_PATH.is_absolute()
    assert lmp.DEFAULT_ARCHIVE_DIR.parent == lmp.LEGACY_CAPABILITIES_PATH.parent
