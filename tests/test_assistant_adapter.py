"""Il modulo puro dell'adattatore Ryzhuk OS -> Ryzhuk Assistant (T-017/AS-5).

`test_assistant_adapter_routes.py` verifica che `server.py` colleghi queste
funzioni correttamente all'HTTP reale; qui si verifica solo la logica di
dominio, isolata - niente server in ascolto."""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

import jsonschema

from ryzhuk_os import assistant_adapter, assistant_proxy, selfedit
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.governor_control import GovernanceState, GovernorMode, mode_for
from ryzhuk_os.owner_inbox import InboxItem
from ryzhuk_os.store import Store

SCHEMA_ROOT = Path(__file__).resolve().parents[2] / "ryzhukai.net" / "docs" / "contracts" / "data"


def _load_schema(name: str) -> dict | None:
    """Gli schema JSON vivono nel repository del sito, non in questo: se non
    e' clonato accanto (CI isolata), i test che li usano si saltano da soli
    invece di fallire per un ambiente incompleto."""
    path = SCHEMA_ROOT / name
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


NODE_SCHEMA = _load_schema("graph-node.schema.json")
EDGE_SCHEMA = _load_schema("graph-edge.schema.json")


class TestPeerToken(unittest.TestCase):
    def test_load_peer_token_creates_a_32_byte_urlsafe_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "peer.token"
            token = assistant_adapter.load_peer_token(path)
            self.assertTrue(path.is_file())
            # base64url senza padding di 32 byte casuali: 43 caratteri.
            self.assertEqual(len(token), 43)
            self.assertRegex(token, r"^[A-Za-z0-9_-]+$")

    def test_load_peer_token_is_stable_across_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "peer.token"
            first = assistant_adapter.load_peer_token(path)
            second = assistant_adapter.load_peer_token(path)
            self.assertEqual(first, second)

    def test_load_peer_token_is_written_with_owner_only_permissions(self):
        if sys.platform == "win32":
            self.skipTest("permessi POSIX non applicabili su Windows")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "peer.token"
            assistant_adapter.load_peer_token(path)
            mode = stat.S_IMODE(path.stat().st_mode)
            self.assertEqual(mode, 0o600)


class TestMirrorToAssistantFolder(unittest.TestCase):
    """Requisito 1: il token specchiato nella cartella dati dell'Assistant."""

    def setUp(self) -> None:
        self._env_backup = {
            key: os.environ.get(key) for key in ("RYZHUK_ASSISTANT_DATA", "LOCALAPPDATA")
        }

    def tearDown(self) -> None:
        for key, value in self._env_backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_written_in_plain_with_owner_only_permissions_outside_windows(self):
        if sys.platform == "win32":
            self.skipTest("questo ramo copre solo il percorso non-Windows")
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["RYZHUK_ASSISTANT_DATA"] = tmp
            os.environ.pop("LOCALAPPDATA", None)
            assistant_proxy.write_peer_token_for_assistant("segreto-di-prova")
            written = Path(tmp) / assistant_proxy.PEER_TOKEN_FILENAME
            self.assertTrue(written.is_file())
            self.assertEqual(written.read_text(encoding="utf-8"), "segreto-di-prova")
            self.assertEqual(stat.S_IMODE(written.stat().st_mode), 0o600)

    def test_no_configured_data_dir_degrades_silently(self):
        os.environ.pop("RYZHUK_ASSISTANT_DATA", None)
        os.environ.pop("LOCALAPPDATA", None)
        # Nessuna cartella configurata: non deve sollevare, ne' scrivere niente.
        assistant_proxy.write_peer_token_for_assistant("segreto-di-prova")


class TestVerifyBearer(unittest.TestCase):
    def setUp(self) -> None:
        self._original = assistant_adapter.PEER_TOKEN
        assistant_adapter.PEER_TOKEN = "il-vero-token-peer"

    def tearDown(self) -> None:
        assistant_adapter.PEER_TOKEN = self._original

    def test_the_right_bearer_token_is_accepted(self):
        self.assertTrue(assistant_adapter.verify_bearer("Bearer il-vero-token-peer"))

    def test_a_wrong_bearer_token_is_rejected(self):
        self.assertFalse(assistant_adapter.verify_bearer("Bearer sbagliato"))

    def test_a_missing_header_is_rejected(self):
        self.assertFalse(assistant_adapter.verify_bearer(""))

    def test_a_non_bearer_scheme_is_rejected(self):
        self.assertFalse(assistant_adapter.verify_bearer("Basic il-vero-token-peer"))

    def test_the_session_style_token_is_never_accepted_here(self):
        # Anche se qualcuno passasse il token del pannello come Bearer, non
        # deve mai coincidere per caso con quello peer (confronto letterale).
        self.assertFalse(assistant_adapter.verify_bearer("Bearer token-di-sessione-del-pannello"))


class TestOrigin(unittest.TestCase):
    def test_all_three_headers_are_required(self):
        with self.assertRaises(assistant_adapter.MissingOrigin):
            assistant_adapter.parse_origin({})

    def test_missing_channel_is_rejected(self):
        with self.assertRaises(assistant_adapter.MissingOrigin):
            assistant_adapter.parse_origin(
                {"X-Ryzhuk-Origin-Type": "owner_command", "X-Ryzhuk-Origin-Command-Id": "c1"}
            )

    def test_unknown_origin_type_is_rejected(self):
        with self.assertRaises(assistant_adapter.MissingOrigin):
            assistant_adapter.parse_origin(
                {
                    "X-Ryzhuk-Origin-Type": "qualcosa-a-caso",
                    "X-Ryzhuk-Origin-Channel": "test",
                    "X-Ryzhuk-Origin-Command-Id": "c1",
                }
            )

    def test_a_valid_origin_parses(self):
        origin = assistant_adapter.parse_origin(
            {
                "X-Ryzhuk-Origin-Type": "owner_command",
                "X-Ryzhuk-Origin-Channel": "cli",
                "X-Ryzhuk-Origin-Command-Id": "c1",
            }
        )
        self.assertEqual(origin.type, "owner_command")
        self.assertEqual(origin.channel, "cli")
        self.assertEqual(origin.command_id, "c1")

    def test_untrusted_content_is_never_allowed_to_act(self):
        origin = assistant_adapter.parse_origin(
            {
                "X-Ryzhuk-Origin-Type": "untrusted_content",
                "X-Ryzhuk-Origin-Channel": "web",
                "X-Ryzhuk-Origin-Command-Id": "c1",
            }
        )
        with self.assertRaises(assistant_adapter.UntrustedOrigin):
            assistant_adapter.guard_not_untrusted(origin)

    def test_owner_command_and_self_initiative_pass_the_untrusted_guard(self):
        for origin_type in ("owner_command", "self_initiative"):
            origin = assistant_adapter.parse_origin(
                {
                    "X-Ryzhuk-Origin-Type": origin_type,
                    "X-Ryzhuk-Origin-Channel": "cli",
                    "X-Ryzhuk-Origin-Command-Id": "c1",
                }
            )
            assistant_adapter.guard_not_untrusted(origin)  # non solleva


class TestEmergency(unittest.TestCase):
    def tearDown(self) -> None:
        # Ogni test riparte da uno stato pulito: il controller e' un singleton
        # di modulo, condiviso con `server.py`.
        assistant_adapter.emergency_controller().state.clear()

    def test_writes_are_not_blocked_by_default(self):
        self.assertFalse(assistant_adapter.writes_blocked())

    def test_block_writes_is_observed_by_writes_blocked(self):
        assistant_adapter.emergency_controller().block_writes()
        self.assertTrue(assistant_adapter.writes_blocked())


class TestIdentity(unittest.TestCase):
    def test_identity_reports_protocol_and_capabilities(self):
        card = assistant_adapter.identity("9.9.9")
        self.assertEqual(card["protocol"], "rz.integration.peer")
        self.assertEqual(card["protocolVersion"], "1.0")
        self.assertEqual(card["ryzhukOsVersion"], "9.9.9")
        self.assertIn("graph", card["capabilities"])


class _FakeLedger:
    def __init__(self, ok: bool) -> None:
        self.ok = ok

    def verify(self) -> dict:
        return {"ok": self.ok}


class _FakeTools:
    def status(self) -> list[dict]:
        return []

    def summary(self) -> dict:
        return {"total": 0, "available": 0, "quarantined": 0, "breakerOpen": 0, "needsConsent": 0}


class _FakeStore:
    """Solo cio' che `governor_mode`/`state_summary` leggono - niente database."""

    def __init__(self, ledger_ok: bool = True, messages: list | None = None) -> None:
        self.ledger = _FakeLedger(ledger_ok)
        self._messages = messages if messages is not None else []
        self.tools = _FakeTools()

    def recent_messages(self, limit: int = 100) -> list:
        return self._messages[:limit]

    def tasks(self) -> list:
        return []

    def workflows(self) -> list:
        return []

    def agents(self) -> list:
        return []

    def credentials(self) -> list:
        return []


class TestGovernorMode(unittest.TestCase):
    """`mode_for()` e' gia' testata in `test_governor.py`: qui solo che
    l'adattatore la richiami davvero con segnali reali (§13 della RFC)."""

    def test_degrades_to_observer_without_telemetry(self):
        store = _FakeStore(ledger_ok=True, messages=[])
        self.assertEqual(assistant_adapter.governor_mode(store), GovernorMode.OBSERVER)

    def test_degrades_to_observer_with_a_broken_ledger(self):
        store = _FakeStore(ledger_ok=False, messages=[{"ms": 12}])
        self.assertEqual(assistant_adapter.governor_mode(store), GovernorMode.OBSERVER)

    def test_is_autonomous_when_every_signal_is_healthy(self):
        store = _FakeStore(ledger_ok=True, messages=[{"ms": 12}])
        self.assertEqual(assistant_adapter.governor_mode(store), GovernorMode.AUTONOMOUS)

    def test_matches_mode_for_directly(self):
        state = GovernanceState(telemetry_ok=True, ledger_ok=True, verifier_ok=True)
        expected = mode_for(assistant_adapter._BASELINE_AUTONOMY, state)
        store = _FakeStore(ledger_ok=True, messages=[{"ms": 1}])
        self.assertEqual(assistant_adapter.governor_mode(store), expected)


class TestStateSummary(unittest.TestCase):
    def test_state_summary_is_never_marked_mock(self):
        summary = assistant_adapter.state_summary(_FakeStore(messages=[{"ms": 1}]), "9.9.9")
        self.assertFalse(summary["mock"])
        self.assertEqual(summary["ryzhukOsVersion"], "9.9.9")
        self.assertIn("governorMode", summary)
        self.assertIn("emergency", summary)
        self.assertIn("tasks", summary)


class TestBuildGraphWithRealStore(unittest.TestCase):
    """Con uno Store vero (su un file temporaneo): il grafo deve restare
    valido rispetto allo schema JSON con dati reali di prova."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(path=Path(self.tmp.name) / "hub.sqlite3")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_graph_has_the_ryzhuk_os_and_governor_nodes(self):
        graph = assistant_adapter.build_graph(self.store, "9.9.9")
        ids = {node["id"] for node in graph["nodes"]}
        self.assertIn("ryzhuk_os", ids)
        self.assertIn("governor", ids)
        self.assertTrue(all(node["mock"] is False for node in graph["nodes"]))
        self.assertTrue(all(edge["mock"] is False for edge in graph["edges"]))

    def test_every_edge_points_to_an_existing_node(self):
        graph = assistant_adapter.build_graph(self.store, "9.9.9")
        ids = {node["id"] for node in graph["nodes"]}
        for edge in graph["edges"]:
            self.assertIn(edge["source"], ids)
            self.assertIn(edge["target"], ids)

    def test_graph_includes_a_real_agent_and_its_model(self):
        self.store.add_agent(name="Programmatore", provider="anthropic", model="claude-opus-5")
        graph = assistant_adapter.build_graph(self.store, "9.9.9")
        node_types = {node["type"] for node in graph["nodes"]}
        self.assertIn("agent", node_types)
        self.assertIn("model", node_types)
        edge_types = {edge["type"] for edge in graph["edges"]}
        self.assertIn("uses_model", edge_types)

    def test_task_created_for_an_office_links_to_its_module_node(self):
        assistant_adapter.create_task(self.store, "web", "Sistema il modulo pagamenti")
        graph = assistant_adapter.build_graph(self.store, "9.9.9")
        edge_types_by_target = {
            edge["type"] for edge in graph["edges"] if edge["source"] == "office:web"
        }
        self.assertIn("executes_task", edge_types_by_target)

    @unittest.skipUnless(
        NODE_SCHEMA is not None, "schema del sito non disponibile in questo checkout"
    )
    def test_every_node_validates_against_the_real_json_schema(self):
        self.store.add_agent(name="Programmatore", provider="anthropic", model="claude-opus-5")
        assistant_adapter.create_task(self.store, "web", "Un compito reale")
        graph = assistant_adapter.build_graph(self.store, "9.9.9")
        for node in graph["nodes"]:
            jsonschema.validate(node, NODE_SCHEMA)

    @unittest.skipUnless(
        EDGE_SCHEMA is not None, "schema del sito non disponibile in questo checkout"
    )
    def test_every_edge_validates_against_the_real_json_schema(self):
        self.store.add_agent(name="Programmatore", provider="anthropic", model="claude-opus-5")
        graph = assistant_adapter.build_graph(self.store, "9.9.9")
        for edge in graph["edges"]:
            jsonschema.validate(edge, EDGE_SCHEMA)

    def test_a_node_schema_rejects_an_unmarked_mock_field_type(self):
        if NODE_SCHEMA is None:
            self.skipTest("schema del sito non disponibile in questo checkout")
        bad = {
            "id": "x",
            "type": "agent",
            "label": "x",
            "owner": "ryzhuk_os",
            "status": "idle",
            "mock": "sì",  # deve essere booleano, non stringa
        }
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(bad, NODE_SCHEMA)


class TestCreateTask(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(path=Path(self.tmp.name) / "hub.sqlite3")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_creates_a_real_task_for_a_real_office(self):
        task = assistant_adapter.create_task(self.store, "web", "Titolo", "dettaglio")
        self.assertTrue(task["detail"].startswith("[web]"))
        self.assertIn("dettaglio", task["detail"])
        stored = self.store.task(task["id"])
        self.assertIsNotNone(stored)

    def test_unknown_office_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            assistant_adapter.create_task(self.store, "ufficio-inventato", "Titolo")

    def test_creating_a_task_is_annotated_in_the_signed_ledger(self):
        before = self.store.ledger.read(limit=1)
        assistant_adapter.create_task(self.store, "web", "Titolo tracciato")
        after = self.store.ledger.read(limit=1)
        self.assertNotEqual(before, after)
        self.assertEqual(after[0]["actorId"], "ryzhuk-assistant")


class TestQueueTaskForApproval(unittest.TestCase):
    def test_enqueues_an_approval_item(self):
        captured: list[InboxItem] = []

        def fake_enqueue(item: InboxItem) -> dict:
            captured.append(item)
            return {"id": item.id, "kind": item.kind, "state": item.state}

        result = assistant_adapter.queue_task_for_approval(
            fake_enqueue, "web", "Titolo", "dettaglio"
        )
        self.assertEqual(result["kind"], "approval")
        self.assertEqual(result["state"], "pending")
        self.assertEqual(captured[0].kind, "approval")
        self.assertIn("Titolo", captured[0].detail)


class TestCreateProposal(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "notes.txt").write_text("prima riga\nseconda riga\n", encoding="utf-8")
        self.store = Store(path=self.root / "data" / "hub.sqlite3")
        self.editor = selfedit.Editor(self.store, root=self.root)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_creates_a_proposal_without_applying_it(self):
        proposal = assistant_adapter.create_proposal(
            self.editor, "Ryzhuk Assistant", "notes.txt", "prima riga", "riga aggiornata"
        )
        self.assertEqual(proposal["state"], "proposta")
        # Il file sul disco non e' toccato: propose() non scrive mai.
        self.assertEqual(
            (self.root / "notes.txt").read_text(encoding="utf-8"), "prima riga\nseconda riga\n"
        )

    def test_a_search_text_that_does_not_exist_is_rejected(self):
        with self.assertRaises(selfedit.EditError):
            assistant_adapter.create_proposal(
                self.editor, "Ryzhuk Assistant", "notes.txt", "testo assente", "x"
            )


class TestAudit(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(path=Path(self.tmp.name) / "hub.sqlite3")
        self.envelope = {
            "specversion": "1.0",
            "id": "evt-1",
            "source": "ryzhuk-assistant",
            "type": "ai.request.completed",
            "time": "2026-09-27T12:00:00Z",
            "subject": "assistant/core",
            "datacontenttype": "application/json",
            "dataschema": "rz.event.domain_event/1.0",
            "data": {"note": "prova"},
            "correlationid": "corr-1",
            "rzactortype": "ai",
            "rzactorid": "ryzhuk-assistant",
            "rzvisibility": "owner",
            "rzrisk": "low",
            "rzschemaversion": "1.1",
        }

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_a_valid_envelope_is_accepted(self):
        assistant_adapter.validate_event_envelope(self.envelope)  # non solleva

    def test_a_missing_field_is_rejected(self):
        broken = dict(self.envelope)
        del broken["rzrisk"]
        with self.assertRaises(ContractValidationError):
            assistant_adapter.validate_event_envelope(broken)

    def test_wrong_source_is_rejected(self):
        broken = dict(self.envelope, source="ryzhuk-os")
        with self.assertRaises(ContractValidationError):
            assistant_adapter.validate_event_envelope(broken)

    def test_unknown_risk_is_rejected(self):
        broken = dict(self.envelope, rzrisk="catastrofico")
        with self.assertRaises(ContractValidationError):
            assistant_adapter.validate_event_envelope(broken)

    def test_annotate_audit_writes_to_the_signed_ledger_with_the_assistant_actor(self):
        row = assistant_adapter.annotate_audit(self.store, self.envelope)
        self.assertEqual(row["agentId"], "ryzhuk-assistant")
        last = self.store.ledger.read(limit=1)[0]
        self.assertEqual(last["actorId"], "ryzhuk-assistant")
        self.assertEqual(last["actor"], "agente")

    def test_annotate_audit_rejects_an_invalid_envelope_without_writing(self):
        before = self.store.ledger.read(limit=1)
        with self.assertRaises(ContractValidationError):
            assistant_adapter.annotate_audit(self.store, {})
        after = self.store.ledger.read(limit=1)
        self.assertEqual(before, after)


class TestRelevantEvents(unittest.TestCase):
    def test_task_and_workflow_events_are_relevant(self):
        self.assertTrue(assistant_adapter.is_relevant_event({"kind": "tasks"}))
        self.assertTrue(assistant_adapter.is_relevant_event({"kind": "workflowDone"}))

    def test_unrelated_events_are_not_relevant(self):
        self.assertFalse(assistant_adapter.is_relevant_event({"kind": "terminalOutput"}))
        self.assertFalse(assistant_adapter.is_relevant_event({}))


if __name__ == "__main__":
    unittest.main()
