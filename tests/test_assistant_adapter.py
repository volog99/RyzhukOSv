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

from ryzhuk_os import (
    assistant_adapter,
    assistant_proxy,
    experience,
    memory_curator,
    permissions,
    quality,
    selfedit,
)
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
        # Nessuna cartella configurata: non deve sollevare, ne' scrivere
        # niente.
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
                {
                    "X-Ryzhuk-Origin-Type": "owner_command",
                    "X-Ryzhuk-Origin-Command-Id": "c1",
                }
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


class _FakeSecurity:
    """Solo cio' che `emergency_indicators` legge: `store.security.active()`."""

    def __init__(self, active: tuple = ()) -> None:
        self._active = active

    def active(self) -> list:
        return list(self._active)


class _FakeComputeControl:
    """Solo cio' che `emergency_indicators` legge da `ControlService` vera:
    `control_state()["killSwitch"]["active"]` - stessa forma del reale
    `compute.control.ControlService.control_state()`."""

    def __init__(self, kill_active: bool = False) -> None:
        self._kill_active = kill_active

    def control_state(self) -> dict:
        return {"killSwitch": {"active": self._kill_active}}


class TestEmergencyIndicators(unittest.TestCase):
    """Revisione Director (decisione 1): niente piu' `_AllowAllBroker`/
    `_EMERGENCY` privati - qui si controllano i 2 controlli REALI che
    esistono davvero (kill switch di sicurezza e del calcolo), con dei fake
    che rispettano la forma delle API vere (`store.security.active()`,
    `compute_control.control_state()`), non un doppio del modulo stesso."""

    def test_writes_are_not_blocked_when_no_real_kill_switch_is_active(self):
        store = _FakeStore()
        store.security = _FakeSecurity()
        self.assertFalse(assistant_adapter.writes_blocked(store, _FakeComputeControl()))

    def test_the_security_kill_switch_alone_blocks_writes(self):
        store = _FakeStore()
        store.security = _FakeSecurity((("global", "*"),))
        self.assertTrue(assistant_adapter.writes_blocked(store, _FakeComputeControl()))

    def test_the_compute_kill_switch_alone_blocks_writes(self):
        store = _FakeStore()
        store.security = _FakeSecurity()
        self.assertTrue(
            assistant_adapter.writes_blocked(store, _FakeComputeControl(kill_active=True))
        )

    def test_the_two_unqueryable_checks_are_reported_as_null_with_a_reason_never_invented(
        self,
    ):
        store = _FakeStore()
        store.security = _FakeSecurity()
        indicators = assistant_adapter.emergency_indicators(store, _FakeComputeControl())
        for key in ("actionExecutorEmergencyStop", "emergencyModuleWriteBlock"):
            self.assertIsNone(indicators[key]["active"])
            self.assertTrue(indicators[key]["reason"])
        # Nessuno dei due, essendo None (non True), fa scattare il blocco da
        # solo.
        self.assertFalse(assistant_adapter.writes_blocked(store, _FakeComputeControl()))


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
        return {
            "total": 0,
            "available": 0,
            "quarantined": 0,
            "breakerOpen": 0,
            "needsConsent": 0,
        }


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
    def _store(self, **kwargs) -> _FakeStore:
        store = _FakeStore(**kwargs)
        store.security = _FakeSecurity()
        return store

    def test_state_summary_is_never_marked_mock(self):
        summary = assistant_adapter.state_summary(
            self._store(messages=[{"ms": 1}]), "9.9.9", _FakeComputeControl()
        )
        self.assertFalse(summary["mock"])
        self.assertEqual(summary["ryzhukOsVersion"], "9.9.9")
        self.assertIn("governorMode", summary)
        self.assertIn("emergency", summary)
        self.assertIn("tasks", summary)

    def test_emergency_reflects_the_real_indicators_not_a_private_flag(self):
        summary = assistant_adapter.state_summary(
            self._store(messages=[{"ms": 1}]),
            "9.9.9",
            _FakeComputeControl(kill_active=True),
        )
        self.assertTrue(summary["emergency"]["writesBlocked"])
        self.assertTrue(summary["emergency"]["indicators"]["computeKillSwitch"]["active"])
        self.assertFalse(summary["emergency"]["indicators"]["securityKillSwitch"]["active"])

    def test_governor_mode_by_class_reports_all_five_classes_from_real_signals(self):
        summary = assistant_adapter.state_summary(
            self._store(ledger_ok=True, messages=[{"ms": 1}]),
            "9.9.9",
            _FakeComputeControl(),
        )
        by_class = summary["governorModeByClass"]
        self.assertEqual(set(by_class), {"g0", "g1", "g2", "g3", "g4"})
        # Segnali tutti sani: g1 autonomo, g0/g4 restano observer per
        # definizione.
        self.assertEqual(by_class["g1"], "autonomous")
        self.assertEqual(by_class["g0"], "observer")
        self.assertEqual(by_class["g4"], "observer")

    def test_governor_mode_by_class_degrades_with_a_broken_ledger_like_governor_mode(
        self,
    ):
        summary = assistant_adapter.state_summary(
            self._store(ledger_ok=False, messages=[{"ms": 1}]),
            "9.9.9",
            _FakeComputeControl(),
        )
        self.assertTrue(all(mode == "observer" for mode in summary["governorModeByClass"].values()))

    def test_governor_signals_are_reported_not_only_the_derived_mode(self):
        summary = assistant_adapter.state_summary(
            self._store(ledger_ok=False, messages=[]), "9.9.9", _FakeComputeControl()
        )
        signals = summary["governorSignals"]
        self.assertFalse(signals["telemetryOk"])
        self.assertFalse(signals["ledgerOk"])
        self.assertIn("verifierOk", signals)
        self.assertTrue(signals["verifierReason"])


class TestBuildGraphWithRealStore(unittest.TestCase):
    """Con uno Store vero (su un file temporaneo): il grafo deve restare
    valido rispetto allo schema JSON con dati reali di prova."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(path=Path(self.tmp.name) / "hub.sqlite3")
        # Windows: il file aperto non si cancella
        self.addCleanup(self.store.close)

    def tearDown(self) -> None:
        # Chiudere la connessione SQLite PRIMA di ripulire la cartella
        # temporanea: su Windows un file ancora aperto non si puo' cancellare
        # (PermissionError WinError 32 su tmp.cleanup() altrimenti).
        self.store.close()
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
        # S03: il task nuovo nasce in DIRECTION anche se chiesto per «web».
        assistant_adapter.create_task(self.store, "web", "Sistema il modulo pagamenti")
        graph = assistant_adapter.build_graph(self.store, "9.9.9")
        edge_types_by_target = {
            edge["type"] for edge in graph["edges"] if edge["source"] == "office:direction"
        }
        self.assertIn("executes_task", edge_types_by_target)

    def test_an_old_task_tagged_web_still_links_to_its_office(self):
        # Riga salvata prima di S03: il tag vecchio resta leggibile.
        self.store.add_task("Compito vecchio", "[web] dettaglio", author="test")
        graph = assistant_adapter.build_graph(self.store, "9.9.9")
        sources = {edge["source"] for edge in graph["edges"] if edge["type"] == "executes_task"}
        self.assertIn("office:web", sources)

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
        # Windows: il file aperto non si cancella
        self.addCleanup(self.store.close)

    def tearDown(self) -> None:
        # Chiudere la connessione SQLite PRIMA di ripulire la cartella
        # temporanea: su Windows un file ancora aperto non si puo' cancellare
        # (PermissionError WinError 32 su tmp.cleanup() altrimenti).
        self.store.close()
        self.tmp.cleanup()

    def test_creates_a_real_task_for_a_real_office(self):
        # S03: legge il valore vecchio «web» e scrive «direction».
        task = assistant_adapter.create_task(self.store, "web", "Titolo", "dettaglio")
        self.assertTrue(task["detail"].startswith("[direction]"))
        self.assertIn("dettaglio", task["detail"])
        stored = self.store.task(task["id"])
        self.assertIsNotNone(stored)

    def test_every_old_office_is_accepted_and_written_as_direction(self):
        for office in ("direction", "web", "design", "strategy", "content"):
            with self.subTest(office=office):
                task = assistant_adapter.create_task(self.store, office, "Titolo")
                self.assertEqual(task["detail"], "[direction]")
                self.assertIn("Direzione", task["ownerName"])

    def test_an_empty_office_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            assistant_adapter.create_task(self.store, "", "Titolo")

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
        # Chiudere la connessione SQLite PRIMA di ripulire la cartella
        # temporanea: su Windows un file ancora aperto non si puo' cancellare
        # (PermissionError WinError 32 su tmp.cleanup() altrimenti).
        self.store.close()
        self.tmp.cleanup()

    def test_creates_a_proposal_without_applying_it(self):
        proposal = assistant_adapter.create_proposal(
            self.editor,
            "Ryzhuk Assistant",
            "notes.txt",
            "prima riga",
            "riga aggiornata",
        )
        self.assertEqual(proposal["state"], "proposta")
        # Il file sul disco non e' toccato: propose() non scrive mai.
        self.assertEqual(
            (self.root / "notes.txt").read_text(encoding="utf-8"),
            "prima riga\nseconda riga\n",
        )

    def test_a_search_text_that_does_not_exist_is_rejected(self):
        with self.assertRaises(selfedit.EditError):
            assistant_adapter.create_proposal(
                self.editor, "Ryzhuk Assistant", "notes.txt", "testo assente", "x"
            )


_VALID_COST = {
    "provider": "anthropic",
    "model": "claude-opus-5",
    "input_tokens": 120,
    "output_tokens": 340,
    "cached_tokens": 0,
    "price_window": "flat",
    "amount": "0.0042",
    "currency": "USD",
}


class TestAudit(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(path=Path(self.tmp.name) / "hub.sqlite3")
        # Windows: il file aperto non si cancella
        self.addCleanup(self.store.close)
        self.envelope = {
            "specversion": "1.0",
            "id": "evt-1",
            "source": "ryzhuk-assistant",
            "type": "ai.request.completed",
            "time": "2026-09-27T12:00:00Z",
            "subject": "assistant/core",
            "datacontenttype": "application/json",
            "dataschema": "rz.event.domain_event/1.0",
            # `type` inizia per "ai.": lo schema canonico impone `data.cost` (§2 requisito).
            "data": {"note": "prova", "cost": dict(_VALID_COST)},
            "correlationid": "corr-1",
            "rzactortype": "ai",
            "rzactorid": "ryzhuk-assistant",
            "rzvisibility": "owner",
            "rzrisk": "low",
            "rzschemaversion": "1.1",
        }

    def tearDown(self) -> None:
        # Chiudere la connessione SQLite PRIMA di ripulire la cartella
        # temporanea: su Windows un file ancora aperto non si puo' cancellare
        # (PermissionError WinError 32 su tmp.cleanup() altrimenti).
        self.store.close()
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

    def test_an_ai_type_event_without_cost_is_rejected(self):
        # Revisione Director (decisione 2): la reimplementazione manuale
        # accettava un evento `ai.*` senza `data.cost` - lo schema canonico
        # reale no. Questo test deve fallire con la vecchia validazione.
        broken = dict(self.envelope, data={"note": "prova senza costo"})
        with self.assertRaises(ContractValidationError):
            assistant_adapter.validate_event_envelope(broken)

    def test_a_non_ai_type_event_does_not_need_cost(self):
        ok = dict(self.envelope, type="task.created", data={"note": "prova"})
        assistant_adapter.validate_event_envelope(ok)  # non solleva

    def test_a_malformed_time_is_rejected(self):
        broken = dict(self.envelope, time="27-09-2026 12:00")
        with self.assertRaises(ContractValidationError):
            assistant_adapter.validate_event_envelope(broken)

    def test_a_time_without_the_required_z_suffix_is_rejected(self):
        broken = dict(self.envelope, time="2026-09-27T12:00:00+02:00")
        with self.assertRaises(ContractValidationError):
            assistant_adapter.validate_event_envelope(broken)

    def test_a_type_that_does_not_match_the_dotted_pattern_is_rejected(self):
        broken = dict(self.envelope, type="TipoConMaiuscole")
        with self.assertRaises(ContractValidationError):
            assistant_adapter.validate_event_envelope(broken)

    def test_a_type_with_a_single_segment_is_rejected(self):
        # Il pattern richiede almeno un punto (2-5 segmenti): "ai" da solo no.
        broken = dict(self.envelope, type="ai", data={"note": "senza segmenti"})
        with self.assertRaises(ContractValidationError):
            assistant_adapter.validate_event_envelope(broken)

    def test_an_unknown_extra_field_is_rejected_by_additional_properties_false(self):
        broken = dict(self.envelope, unexpectedField="qualcosa")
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


class TestSearchSharedMemory(unittest.TestCase):
    """T-018b3a: `GET /memory/search` dell'Adapter - attore dedicato
    `ryzhuk-assistant`, ACL rispettate, `secret` sempre mascherato."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(path=Path(self.tmp.name) / "hub.sqlite3")
        # Windows: il file aperto non si cancella
        self.addCleanup(self.store.close)

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def test_a_project_level_memory_is_visible(self):
        self.store.shared_memory.remember(
            "project",
            "sito",
            "usiamo Postgres in produzione",
            {"id": "admin", "role": "admin"},
        )
        results = assistant_adapter.search_shared_memory(self.store, "Postgres")
        self.assertEqual(len(results), 1)
        self.assertIn("Postgres", results[0]["text"])

    def test_a_system_level_memory_is_never_returned(self):
        """`system` e' leggibile solo dal proprietario (`can_read`): l'attore
        dell'Adapter non e' mai il proprietario."""
        self.store.shared_memory.remember(
            "system",
            "core",
            "regola globale segreta di configurazione",
            {"id": "admin", "role": "admin"},
        )
        results = assistant_adapter.search_shared_memory(self.store, "regola")
        self.assertEqual(results, [])

    def test_another_agents_own_scope_is_never_returned(self):
        """`agent` e' visibile solo al proprietario o a quell'agente stesso -
        mai a `ryzhuk-assistant` per l'ambito di un altro agente."""
        self.store.shared_memory.remember(
            "agent",
            "un-altro-agente",
            "appunto privato di un altro agente",
            {"id": "admin", "role": "admin"},
        )
        results = assistant_adapter.search_shared_memory(self.store, "appunto")
        self.assertEqual(results, [])

    def test_a_secret_memory_never_leaves_in_clear(self):
        self.store.shared_memory.remember(
            "project",
            "sito",
            "la chiave API e' sk-test-1234567890",
            {"id": "admin", "role": "admin"},
            sensitivity="secret",
        )
        results = assistant_adapter.search_shared_memory(self.store, "chiave")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["text"], assistant_adapter.SECRET_TEXT_MASK)
        self.assertNotIn("sk-test-1234567890", results[0]["text"])


def _memory_curator_sources(store: Store) -> memory_curator.CuratorSources:
    owner = {"id": "admin", "role": "admin"}

    def existing_records(level, scope_id):
        return store.shared_memory.recall(owner, level, scope_id, 1000)

    return memory_curator.CuratorSources(
        score_record=quality.score_record,
        exact_duplicate_hashes=quality.exact_duplicate_hashes,
        contains_secret=experience.contains_secret,
        existing_records=existing_records,
        remember=store.shared_memory.remember,
        patch=store.shared_memory.patch,
        archive=store.shared_memory.archive,
    )


class TestProposeSharedMemories(unittest.TestCase):
    """T-018b3a: `POST /memory/propose` dell'Adapter - sempre tramite il
    Memory Curator, `self_initiative` sempre in coda (ADR-079)."""

    GOOD_FACTORS = {
        "provenance": 1.0,
        "verification": 1.0,
        "relevance": 1.0,
        "completeness": 1.0,
        "novelty": 1.0,
        "authorization": 1.0,
        "outcome": 1.0,
    }

    def setUp(self) -> None:
        from ryzhuk_os.memory_curator import ReviewQueue

        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(path=Path(self.tmp.name) / "hub.sqlite3")
        # Windows: il file aperto non si cancella
        self.addCleanup(self.store.close)
        self.owner = {"id": "admin", "role": "admin"}
        self.queue = ReviewQueue(Path(self.tmp.name) / "curator.sqlite3")

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def test_self_initiative_of_a_clean_candidate_is_queued_not_saved(self):
        candidate = {
            "level": "project",
            "scope_id": "sito",
            "text": "il progetto usa Postgres in produzione",
            "quality_factors": self.GOOD_FACTORS,
        }
        result = assistant_adapter.propose_shared_memories(
            [candidate],
            _memory_curator_sources(self.store),
            self.owner,
            self.queue,
            "self_initiative",
        )
        self.assertEqual(result["saved"], [])
        self.assertEqual(len(result["queued"]), 1)
        self.assertEqual(result["queued"][0]["status"], "needs_review")

    def test_owner_command_of_a_clean_candidate_is_saved(self):
        candidate = {
            "level": "project",
            "scope_id": "sito",
            "text": "il progetto usa Postgres in produzione",
            "quality_factors": self.GOOD_FACTORS,
        }
        result = assistant_adapter.propose_shared_memories(
            [candidate],
            _memory_curator_sources(self.store),
            self.owner,
            self.queue,
            "owner_command",
        )
        self.assertEqual(len(result["saved"]), 1)
        self.assertEqual(result["queued"], [])

    def test_a_secret_candidate_always_goes_to_queue_even_on_owner_command(self):
        candidate = {
            "level": "project",
            "scope_id": "sito",
            "text": "la password è hunter2 per il server",
            "quality_factors": self.GOOD_FACTORS,
        }
        result = assistant_adapter.propose_shared_memories(
            [candidate],
            _memory_curator_sources(self.store),
            self.owner,
            self.queue,
            "owner_command",
        )
        self.assertEqual(result["saved"], [])
        self.assertEqual(len(result["queued"]), 1)
        self.assertEqual(result["queued"][0]["status"], "sensitive")


class TestEnvelopeSchemaCopy(unittest.TestCase):
    """Requisito 2: la copia locale dello schema deve restare uguale alla
    fonte canonica del sito - se il checkout non ce l'ha accanto (CI
    isolata), il test si salta invece di fallire per un ambiente incompleto."""

    CANONICAL = (
        Path(__file__).resolve().parents[2]
        / "ryzhukai.net"
        / "docs"
        / "contracts"
        / "data"
        / "event-envelope.schema.json"
    )

    @unittest.skipUnless(
        CANONICAL.is_file(),
        "schema canonico del sito non disponibile in questo checkout",
    )
    def test_local_copy_matches_the_canonical_schema_byte_for_byte(self):
        canonical = json.loads(self.CANONICAL.read_text(encoding="utf-8"))
        self.assertEqual(assistant_adapter.EVENT_ENVELOPE_SCHEMA, canonical)


class TestAssistantAgentLevels(unittest.TestCase):
    """`permissions.py`: l'agente sintetico `ryzhuk-assistant` (RFC-008 §5) -
    nessuna riga nella tabella `agents`, i livelli vivono nella manopola
    dedicata e si comportano come quelli di un agente vero."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(path=Path(self.tmp.name) / "hub.sqlite3")
        # Windows: il file aperto non si cancella
        self.addCleanup(self.store.close)

    def test_defaults_to_the_general_level_with_no_override(self):
        levels = permissions.assistant_levels(self.store)
        self.assertEqual(levels["comandi"], permissions.default_of("comandi"))

    def test_set_assistant_levels_overrides_only_that_capability(self):
        # B2 (revisione Director): la manopola memorizza il livello CHIESTO,
        # non gia' capato - il tetto col generale si applica in lettura
        # (`assistant_agent`/`assistant_levels`), non in scrittura. "comandi"
        # e' OFF di default a livello generale, quindi l'EFFETTIVO resta OFF
        # anche se l'override memorizzato e' ON.
        applied = permissions.set_assistant_levels(self.store, {"comandi": permissions.ON})
        self.assertEqual(applied["comandi"], permissions.OFF)
        # Il generale non e' toccato: un altro agente vero lo vedrebbe
        # invariato.
        self.assertEqual(permissions.global_state(self.store, "comandi"), permissions.OFF)
        # Se il proprietario alza poi il generale, l'override gia' scritto si
        # applica SUBITO, senza una nuova `set_assistant_levels` (B2: min fra
        # memorizzato e generale di OGGI, sempre ricalcolato in lettura).
        self.store.set_setting("cap.comandi", permissions.ON)
        self.assertEqual(permissions.assistant_levels(self.store)["comandi"], permissions.ON)
        self.assertEqual(permissions.global_state(self.store, "comandi"), permissions.ON)

    def test_an_unknown_capability_key_is_ignored(self):
        applied = permissions.set_assistant_levels(self.store, {"non_esiste": permissions.ON})
        self.assertNotIn("non_esiste", applied)

    def test_a_non_state_value_removes_the_override(self):
        permissions.set_assistant_levels(self.store, {"comandi": permissions.ON})
        applied = permissions.set_assistant_levels(self.store, {"comandi": "boh"})
        self.assertEqual(applied["comandi"], permissions.default_of("comandi"))


class TestSyncAssistantPermissions(unittest.TestCase):
    """`assistant_adapter.sync_assistant_permissions`: la sincronizzazione
    della matrice D8 verso l'agente `ryzhuk-assistant` di `permissions.py`
    (RFC-008 §5, ultimo paragrafo) - mai piu' permissiva di quanto l'agente
    ha gia', permessi sconosciuti fuori discussione qui (li rifiuta la rotta
    HTTP prima), `governor_manage` mai concesso."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(path=Path(self.tmp.name) / "hub.sqlite3")
        # Windows: il file aperto non si cancella
        self.addCleanup(self.store.close)

    def test_a_mapped_permission_turns_on_its_capability(self):
        # "memoria" e' gia' ON di default (permissions.py): il tetto lo
        # consente, quindi la richiesta della matrice passa per intero.
        result = assistant_adapter.sync_assistant_permissions(self.store, {"memory_read": "on"})
        self.assertEqual(result.applied["memoria"], permissions.ON)
        # gia' ON: nessun cambiamento da scrivere
        self.assertEqual(result.diff, {})

    def test_a_mapped_permission_can_only_narrow_a_capability_that_defaults_on(self):
        # "comandi" e' OFF di default: chiedere "on" senza che il proprietario
        # l'abbia gia' concesso all'agente in permissions.py non lo sblocca -
        # e' proprio il "mai piu' permissivo" del requisito 1.
        result = assistant_adapter.sync_assistant_permissions(
            self.store, {"execute_commands": "on"}
        )
        self.assertEqual(result.applied["comandi"], permissions.OFF)
        self.assertEqual(result.diff, {})

    def test_turning_it_off_then_on_again_restores_it_up_to_the_global_ceiling(self):
        # B1 (revisione Director, bug bloccante): il tetto NON e' piu' lo
        # stato PRECEDENTE dell'agente - quel comportamento era un cricchetto
        # solo verso il basso, e una volta spenta una capacita' nessuna sync
        # poteva piu' riaccenderla. Il tetto e' il generale di Ryzhuk OS: se
        # il proprietario lo tiene acceso, spegnere e poi riaccendere nella
        # matrice torna davvero acceso.
        self.store.set_setting("cap.comandi", permissions.ON)
        assistant_adapter.sync_assistant_permissions(self.store, {"execute_commands": "off"})
        result = assistant_adapter.sync_assistant_permissions(
            self.store, {"execute_commands": "on"}
        )
        self.assertEqual(result.applied["comandi"], permissions.ON)

    def test_a_request_above_the_global_ceiling_is_capped_to_the_global(self):
        self.store.set_setting("cap.comandi", permissions.ASK)
        result = assistant_adapter.sync_assistant_permissions(
            self.store, {"execute_commands": "on"}
        )
        self.assertEqual(result.applied["comandi"], permissions.ASK)

    def test_lowering_the_global_after_a_sync_lowers_the_effective_without_a_new_sync(
        self,
    ):
        # B2, visto dal lato della sync: nessuna nuova chiamata a
        # `sync_assistant_permissions` serve per riflettere un generale
        # abbassato - `assistant_levels` lo ricalcola ogni volta che e' letto.
        self.store.set_setting("cap.comandi", permissions.ON)
        assistant_adapter.sync_assistant_permissions(self.store, {"execute_commands": "on"})
        self.assertEqual(permissions.assistant_levels(self.store)["comandi"], permissions.ON)
        self.store.set_setting("cap.comandi", permissions.OFF)
        self.assertEqual(permissions.assistant_levels(self.store)["comandi"], permissions.OFF)

    def test_lowering_the_request_lowers_the_agent_immediately(self):
        self.store.set_setting("cap.comandi", permissions.ON)
        permissions.set_assistant_levels(self.store, {"comandi": permissions.ON})
        result = assistant_adapter.sync_assistant_permissions(
            self.store, {"execute_commands": "off"}
        )
        self.assertEqual(result.applied["comandi"], permissions.OFF)

    def test_the_umbrella_permission_caps_every_mapped_capability(self):
        result = assistant_adapter.sync_assistant_permissions(
            self.store,
            {"execute_commands": "on", "memory_read": "on", "ryzhuk_os_control": "off"},
        )
        self.assertEqual(result.applied["comandi"], permissions.OFF)
        self.assertEqual(result.applied["memoria"], permissions.OFF)

    def test_the_umbrella_off_turns_off_every_ryzhuk_os_capability_not_only_the_mapped_five(
        self,
    ):
        # B3 (revisione Director): l'ombrello vale su TUTTE le capacita' di
        # `permissions.CAPABILITIES`, non solo sulle 5 con una voce diretta
        # nella matrice - anche "rispondere" (ON di default) e "instradare"
        # (senza equivalente nella matrice) devono spegnersi.
        result = assistant_adapter.sync_assistant_permissions(
            self.store, {"ryzhuk_os_control": "off"}
        )
        applied = result.applied
        self.assertEqual(applied["rispondere"], permissions.OFF)
        self.assertEqual(applied["instradare"], permissions.OFF)
        self.assertTrue(all(level == permissions.OFF for level in applied.values()))

    def test_the_umbrella_back_on_does_not_by_itself_re_elevate_unmapped_capabilities(
        self,
    ):
        # Spegnere e riaccendere l'ombrello toglie solo il tetto: non
        # ripristina da solo le capacita' che non erano state richieste.
        assistant_adapter.sync_assistant_permissions(self.store, {"ryzhuk_os_control": "off"})
        result = assistant_adapter.sync_assistant_permissions(
            self.store, {"ryzhuk_os_control": "on"}
        )
        self.assertEqual(result.applied["rispondere"], permissions.OFF)

    def test_governor_manage_is_never_granted(self):
        result = assistant_adapter.sync_assistant_permissions(self.store, {"governor_manage": "on"})
        self.assertEqual(result.blocked, ["governor_manage"])
        self.assertNotIn("governor_manage", result.applied)
        # Nessuna capacita' del Governor esiste comunque in permissions.py: la
        # sincronizzazione non ha nemmeno un bersaglio a cui concederlo.
        self.assertNotIn("governor", result.applied)

    def test_a_permission_without_an_equivalent_capability_is_accepted_but_unmapped(
        self,
    ):
        result = assistant_adapter.sync_assistant_permissions(self.store, {"read_files": "on"})
        self.assertEqual(result.unmapped, ["read_files"])
        self.assertEqual(result.diff, {})

    def test_no_diff_when_the_request_matches_the_current_state(self):
        result = assistant_adapter.sync_assistant_permissions(
            self.store, {"execute_commands": "off"}
        )
        self.assertEqual(result.diff, {})


class TestRelevantEvents(unittest.TestCase):
    def test_task_and_workflow_events_are_relevant(self):
        self.assertTrue(assistant_adapter.is_relevant_event({"kind": "tasks"}))
        self.assertTrue(assistant_adapter.is_relevant_event({"kind": "workflowDone"}))

    def test_unrelated_events_are_not_relevant(self):
        self.assertFalse(assistant_adapter.is_relevant_event({"kind": "terminalOutput"}))
        self.assertFalse(assistant_adapter.is_relevant_event({}))


if __name__ == "__main__":
    unittest.main()
