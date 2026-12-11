"""Contratto 8 del piano «Plancia della squadra» (S13): eventi della squadra sul flusso SSE.

Ogni `kind` nuovo (spec sez. 6) ha un ramo in `squad-event.schema.json`; `publish`
(`server.py`) lascia passare solo eventi validi, una volta sola per `event_id`, e mai
un evento che contiene una chiave del vault. Privacy, riga 1 della sez. 2bis, parte
SSE: durante una chiamata finta la chiave sentinella non compare negli eventi emessi.
"""

from __future__ import annotations

import hashlib
import json
import logging
import queue
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import jsonschema

from ryzhuk_os import cost_governor, event_buffer, pricing, providers, server
from ryzhuk_os import store as store_module
from ryzhuk_os.hub import Hub
from ryzhuk_os.store import Store

SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "schemas" / "contracts" / "squad-event.schema.json"
)
SENTINEL = "sk-SENTINELLA-0000-non-deve-uscire-mai"


def _base(kind: str, channel: str = "common", **fields) -> dict:
    event = {
        "event_id": "ev-" + kind,
        "kind": kind,
        "squad_id": "squadra-1",
        "agent_id": "agente-1",
        "channel": channel,
    }
    event.update(fields)
    return event


SAMPLES = {
    "squad.chat": _base("squad.chat", "chat", author="owner", message_id="m1", preview="ciao"),
    "squad.board": _base("squad.board", "private_to_lead", post_id="p1", post_kind="domanda"),
    "squad.agentMessage": _base(
        "squad.agentMessage", "handoff", thread="organization.internal.r1", message_id="m2"
    ),
    "squad.agentStatus": _base("squad.agentStatus", "assignment", status="working", progress=40),
    "squad.turnCost": _base(
        "squad.turnCost",
        "assignment",
        reservation_id="r1",
        model="claude-opus-5",
        cost_eur=0.02,
        month_spent_eur=1.5,
        monthly_cap_eur=10,
    ),
    "edit.live": _base(
        "edit.live", "assignment", path="app/main.py", source="watcher", seq=0, diff="+x = 1"
    ),
    "edit.proposal": _base("edit.proposal", "assignment", proposal_id="pr1", state="open"),
    "gate.ask": _base("gate.ask", "chat", request_id="q1", capability="shell", detail="ls"),
    "squad.checkpoint": _base(
        "squad.checkpoint", "common", checkpoint_id="c1", project_phase="plan"
    ),
}


def _schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


class _Subscriber:
    """Un browser finto collegato al flusso SSE."""

    def __init__(self, case: unittest.TestCase):
        self.queue: queue.Queue = queue.Queue(maxsize=256)
        with server.SUBSCRIBERS_LOCK:
            server.SUBSCRIBERS.append(self.queue)
        case.addCleanup(self._close)

    def _close(self):
        with server.SUBSCRIBERS_LOCK:
            if self.queue in server.SUBSCRIBERS:
                server.SUBSCRIBERS.remove(self.queue)

    def received(self) -> list[dict]:
        out = []
        while True:
            try:
                out.append(json.loads(self.queue.get_nowait()))
            except queue.Empty:
                return out


class TestSchema(unittest.TestCase):
    def test_every_kind_has_exactly_one_branch(self):
        schema = _schema()
        jsonschema.Draft202012Validator.check_schema(schema)
        branches = [b["properties"]["kind"]["const"] for b in schema["oneOf"]]
        self.assertEqual(sorted(branches), sorted(set(branches)))
        self.assertEqual(set(branches), set(schema["properties"]["kind"]["enum"]))
        self.assertEqual(set(branches), set(event_buffer.SQUAD_EVENT_KINDS))
        self.assertEqual(set(SAMPLES), set(event_buffer.SQUAD_EVENT_KINDS))

    def test_samples_are_valid_and_broken_ones_are_not(self):
        validator = jsonschema.Draft202012Validator(_schema())
        for kind, sample in SAMPLES.items():
            with self.subTest(kind=kind):
                validator.validate(sample)
        broken = [
            dict(SAMPLES["squad.chat"], channel="common"),
            dict(SAMPLES["squad.chat"], api_key="x"),
            dict(SAMPLES["edit.live"], author="owner"),
            {k: v for k, v in SAMPLES["gate.ask"].items() if k != "squad_id"},
            dict(SAMPLES["squad.agentStatus"], status="dorme"),
            dict(SAMPLES["squad.turnCost"], cost_eur=-1),
            dict(SAMPLES["squad.board"], event_id=""),
            dict(SAMPLES["squad.board"], kind="squad.altro"),
        ]
        for event in broken:
            with self.subTest(event=event):
                self.assertFalse(validator.is_valid(event))


    def test_edit_proposal_accepts_rolled_back_and_keeps_the_old_states(self):
        # S15b parte B1: il ripristino di una proposta arriva alla plancia come stato.
        validator = jsonschema.Draft202012Validator(_schema())
        for state in ("open", "accepted", "rejected", "applied", "rolled_back"):
            with self.subTest(state=state):
                validator.validate(dict(SAMPLES["edit.proposal"], state=state))
        for state in ("applying", "ripristinata", ""):
            with self.subTest(state=state):
                self.assertFalse(validator.is_valid(dict(SAMPLES["edit.proposal"], state=state)))


class TestPublish(unittest.TestCase):
    def setUp(self):
        self.gate = event_buffer.SquadEventGate(secrets=dict)
        patcher = mock.patch.object(server, "SQUAD_GATE", self.gate)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.browser = _Subscriber(self)

    def test_every_kind_published_reaches_the_browser_valid(self):
        validator = jsonschema.Draft202012Validator(_schema())
        for sample in SAMPLES.values():
            server.publish(sample)
        received = self.browser.received()
        self.assertEqual([e["kind"] for e in received], list(SAMPLES))
        for event in received:
            validator.validate(event)

    def test_an_invalid_squad_event_stays_home_with_a_readable_reason(self):
        with self.assertLogs("ryzhuk_os.server", level=logging.WARNING) as logs:
            server.publish(dict(SAMPLES["squad.chat"], api_key=SENTINEL))
            server.publish(dict(SAMPLES["edit.live"], path=""))
        self.assertEqual(self.browser.received(), [])
        dead = self.gate.dead_letters()
        self.assertEqual([d["kind"] for d in dead], ["squad.chat", "edit.live"])
        self.assertTrue(all(d["problems"] for d in dead))
        self.assertTrue(all("event_id" not in d for d in dead))
        expected = hashlib.sha256(b"ev-squad.chat").hexdigest()[:12]
        self.assertEqual(dead[0]["event_ref"], expected)
        written = json.dumps(dead) + "\n".join(logs.output)
        self.assertNotIn(SENTINEL, written)
        self.assertNotIn("Error", written)

    def test_the_same_event_id_is_published_once(self):
        server.publish(SAMPLES["squad.agentStatus"])
        server.publish(dict(SAMPLES["squad.agentStatus"], status="stopped"))
        self.assertEqual(len(self.browser.received()), 1)

    def test_old_events_and_empty_values_pass_as_before(self):
        server.publish({"kind": "roomIdle", "roomId": "r1"})
        server.publish({})
        received = self.browser.received()
        self.assertEqual(received, [{"kind": "roomIdle", "roomId": "r1"}, {}])

    def test_empty_squad_event_is_refused(self):
        with self.assertLogs("ryzhuk_os.server", level=logging.WARNING):
            server.publish({"kind": "squad.chat"})
            server.publish(_base("squad.chat", "chat", author="", message_id=""))
        self.assertEqual(self.browser.received(), [])


class TestGate(unittest.TestCase):
    def test_schema_is_loaded_at_first_use_not_at_import(self):
        code = (
            "from ryzhuk_os import event_buffer as e; "
            "print(e._squad_validator.cache_info().currsize); "
            "e.SquadEventGate().check({'kind': 'squad.chat'}); "
            "print(e._squad_validator.cache_info().currsize)"
        )
        root = Path(__file__).resolve().parents[2]
        out = subprocess.run(
            [sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=60
        )
        self.assertEqual(out.stdout.split(), ["0", "1"], out.stderr[-400:])

    def test_duplicates_are_recognised_before_reading_the_keys(self):
        calls = []

        def secrets():
            calls.append(1)
            return {}

        gate = event_buffer.SquadEventGate(secrets=secrets)
        self.assertTrue(gate.check(SAMPLES["squad.chat"])["accepted"])
        again = gate.check(SAMPLES["squad.chat"])
        self.assertTrue(again["duplicate"])
        self.assertEqual(len(calls), 1)

    def test_an_empty_event_id_leaves_an_empty_reference(self):
        gate = event_buffer.SquadEventGate(secrets=dict)
        gate.check({"kind": "squad.chat"})
        self.assertEqual(gate.dead_letters()[0]["event_ref"], "")

    def test_empty_and_odd_inputs_do_not_break(self):
        gate = event_buffer.SquadEventGate(secrets=dict)
        self.assertTrue(gate.check({})["accepted"])
        self.assertFalse(gate.check({"kind": "squad.board"})["accepted"])
        self.assertFalse(gate.check(dict(SAMPLES["squad.board"], event_id=None))["accepted"])

    def test_a_failing_secret_lookup_refuses_squad_events(self):
        def broken():
            raise OSError("disco")

        verdict = event_buffer.SquadEventGate(secrets=broken).check(SAMPLES["squad.chat"])
        self.assertFalse(verdict["accepted"])
        self.assertNotIn("OSError", " ".join(verdict["problems"]))

    def test_memory_of_ids_is_bounded(self):
        gate = event_buffer.SquadEventGate(secrets=dict, memory=2)
        for n in range(3):
            self.assertTrue(gate.check(dict(SAMPLES["squad.chat"], event_id=f"e{n}"))["accepted"])
        again = gate.check(dict(SAMPLES["squad.chat"], event_id="e0"))
        self.assertTrue(again["accepted"])
        self.assertFalse(again.get("duplicate", False))


_ORIGINAL_CALENDAR_PATH = pricing.CALENDAR_PATH


class _FakeModel:
    """Riceve la chiave come un fornitore vero e risponde con un uso finto."""

    def __init__(self):
        self.secrets: list[str] = []

    def __call__(
        self, agent, secret, system, messages, on_chunk, cancelled=lambda: False, register=None
    ):
        self.secrets.append(secret)
        on_chunk("fatto")
        return {"tokensIn": 120, "tokensOut": 40}


class TestTheKeyNeverReachesTheBrowser(unittest.TestCase):
    def setUp(self):
        pricing.CALENDAR_PATH = Path(tempfile.mkdtemp()) / "calendar.json"
        self.addCleanup(setattr, pricing, "CALENDAR_PATH", _ORIGINAL_CALENDAR_PATH)
        self.store = Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")
        self.addCleanup(cost_governor.forget_reservations, self.store)
        credential = self.store.add_credential("anthropic", "principale", SENTINEL)
        self.agent = self.store.add_agent(
            name="Dora",
            kind="api",
            provider="anthropic",
            model="claude-opus-5",
            credentialId=credential["id"],
        )
        self.fake = _FakeModel()
        original_run = providers.run
        providers.run = self.fake
        self.addCleanup(setattr, providers, "run", original_run)

    def test_events_of_a_fake_call_never_carry_the_key(self):
        emitted: list[dict] = []
        hub = Hub(self.store, emitted.append)
        hub.say_to_agent(self.agent["id"], "ciao")
        thread = "agent:" + self.agent["id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and len(self.store.messages(thread)) < 2:
            time.sleep(0.05)
        self.assertEqual(self.fake.secrets, [SENTINEL])
        self.assertTrue(emitted)
        self.assertNotIn(SENTINEL, json.dumps(emitted, ensure_ascii=False, default=str))

    def test_the_store_unseals_each_key_once_for_the_check(self):
        other = self.store.add_credential("openai", "", "sk-altra-chiave-finta-1234")
        with mock.patch("ryzhuk_os.store.unseal", wraps=store_module.unseal) as spy:
            secrets = self.store.credential_secrets()
        self.assertEqual(secrets[other["id"]], "sk-altra-chiave-finta-1234")
        self.assertIn(SENTINEL, secrets.values())
        self.assertEqual(spy.call_count, 2)
        self.assertEqual(Store(Path(tempfile.mkdtemp()) / "vuoto.sqlite3").credential_secrets(), {})

    def test_a_squad_event_carrying_the_key_is_stopped_at_publish(self):
        browser = _Subscriber(self)
        with mock.patch.object(server, "STORE", self.store):
            with self.assertLogs("ryzhuk_os.server", level=logging.WARNING) as logs:
                server.publish(dict(SAMPLES["edit.live"], event_id="ev-k", diff="+k=" + SENTINEL))
            server.publish(dict(SAMPLES["edit.live"], event_id="ev-ok"))
        received = browser.received()
        self.assertEqual([e["event_id"] for e in received], ["ev-ok"])
        self.assertNotIn(SENTINEL, "\n".join(logs.output))
        self.assertNotIn(SENTINEL, json.dumps(server.SQUAD_GATE.dead_letters()))


if __name__ == "__main__":
    unittest.main()
