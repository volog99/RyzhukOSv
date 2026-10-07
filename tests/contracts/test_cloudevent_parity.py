"""Contract test dell'adapter CloudEvents di Ryzhuk OS (T-005b, RFC-001 §3.3).

Cosa verifica, e perché conta:

1. il giro interno 1.0 → CloudEvents 1.1 → 1.0 non perde informazione;
2. gli esempi golden condivisi con il sito passano lo schema JSON e restano
   identici, mentre i tre non validi falliscono (contract testing fra i due
   repository, senza dipendenze di rete);
3. la copia delle fixture non diverge dalla fonte dichiarata (hash SHA-256 nel
   manifesto): se qualcuno modifica un file senza aggiornare il manifesto, il
   test lo dice.
"""

import hashlib
import json
import unittest
from pathlib import Path

from ryzhuk_os.cloud_bridge import event_parity
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.events import EventEnvelope

try:  # dipendenza solo di sviluppo (extra `dev`)
    import jsonschema

    HAS_JSONSCHEMA = True
except ImportError:  # pragma: no cover - ambiente senza dev extra
    HAS_JSONSCHEMA = False

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "contracts" / "events"
MANIFEST = FIXTURES / "MANIFEST.sha256"
SCHEMA = FIXTURES / "event-envelope.schema.json"

VALID_EXAMPLES = (
    "valid-quote-accepted.json",
    "valid-customer-brief-created.json",
    "valid-customer-brief-confirmed.json",
    "valid-ai-run-completed.json",
)
INVALID_EXAMPLES = (
    "invalid-uppercase-extension.json",
    "invalid-cost-float.json",
    "invalid-missing-actor.json",
)


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _manifest() -> dict[str, str]:
    entries: dict[str, str] = {}
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        digest, name = line.split(maxsplit=1)
        entries[name.strip()] = digest
    return entries


class TestFixtureManifest(unittest.TestCase):
    def test_manifest_covers_every_example(self):
        self.assertEqual(sorted(_manifest()), sorted(VALID_EXAMPLES + INVALID_EXAMPLES))

    def test_every_fixture_matches_its_sha256(self):
        for name, expected in _manifest().items():
            actual = hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest()
            self.assertEqual(actual, expected, f"hash diverso per {name}")


def _event() -> EventEnvelope:
    return EventEnvelope(
        id="1f2e3d4c5b6a79887766554433221100",
        event_type="ai.run.completed",
        source="ryzhuk-os",
        subject="missions/m_42",
        time="2026-09-27T10:40:00Z",
        data={"phase_code": "build", "cost": {"amount": "0.008756"}},
        correlation_id="m_42",
        causation_id="2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7a",
        dataschema="rz.event.ai_run_completed/1.0",
        actor_type="ai",
        actor_id="office.web.generator",
        visibility="restricted",
        risk="low",
        project="p_1",
        division="web",
    )


class TestCloudEventRoundTrip(unittest.TestCase):
    def test_round_trip_keeps_every_field(self):
        event = _event()
        self.assertEqual(EventEnvelope.from_cloudevent(event.to_cloudevent()), event)

    def test_cloudevent_has_every_required_attribute(self):
        payload = _event().to_cloudevent()
        for key in (
            "specversion",
            "id",
            "source",
            "type",
            "time",
            "subject",
            "datacontenttype",
            "dataschema",
            "data",
            "correlationid",
            "rzactortype",
            "rzactorid",
            "rzvisibility",
            "rzrisk",
            "rzschemaversion",
        ):
            self.assertIn(key, payload, f"manca {key}")

    def test_extension_names_are_lowercase(self):
        # CloudEvents ammette nei nomi delle estensioni solo minuscole e cifre:
        # è il motivo per cui la 1.0 di Ryzhuk OS (camelCase) non era conforme.
        for key in _event().to_cloudevent():
            self.assertEqual(key, key.lower(), f"estensione non conforme: {key}")

    def test_missing_dataschema_is_an_explicit_error(self):
        event = EventEnvelope.new(
            event_type="ai.run.completed",
            source="ryzhuk-os",
            subject="missions/m_1",
            data={},
            correlation_id="m_1",
        )
        with self.assertRaisesRegex(ContractValidationError, "dataschema"):
            event.to_cloudevent()

    def test_internal_dict_is_unchanged_without_extensions(self):
        event = EventEnvelope.new(
            event_type="ryzhukos.work_order.created.v1",
            source="ryzhukos://ryzhuk_os",
            subject="work-order/wo-1",
            data={"workOrderId": "wo-1"},
            correlation_id="corr-1",
        )
        payload = event.to_dict()
        for key in (
            "actorType",
            "actorId",
            "visibility",
            "risk",
            "project",
            "division",
        ):
            self.assertNotIn(key, payload)
        self.assertEqual(EventEnvelope.from_dict(payload), event)

    def test_extensions_survive_the_internal_round_trip(self):
        event = _event()
        self.assertEqual(EventEnvelope.from_dict(event.to_dict()), event)

    def test_unknown_extension_values_are_rejected(self):
        base = dict(
            id="x",
            event_type="a.b",
            source="src",
            subject="sub",
            time="t",
            data={},
            correlation_id="c",
        )
        with self.assertRaisesRegex(ContractValidationError, "actor_type"):
            EventEnvelope(**base, actor_type="robot")
        with self.assertRaisesRegex(ContractValidationError, "visibility"):
            EventEnvelope(**base, visibility="public")
        with self.assertRaisesRegex(ContractValidationError, "risk"):
            EventEnvelope(**base, risk="extreme")

    def test_actor_id_may_not_be_an_email(self):
        with self.assertRaisesRegex(ContractValidationError, "email"):
            EventEnvelope(
                id="x",
                event_type="a.b",
                source="src",
                subject="sub",
                time="t",
                data={},
                correlation_id="c",
                actor_id="a@b.it",
            )

    def test_versions_1_0_and_1_1_are_both_registered(self):
        from ryzhuk_os.contracts import decode_contract, encode_contract
        from ryzhuk_os.contracts.codec import _REGISTRY

        self.assertIn(("domain-event", "1.0"), _REGISTRY)
        self.assertIn(("domain-event", "1.1"), _REGISTRY)
        event = _event()
        self.assertEqual(decode_contract(encode_contract(event)), event)

    def test_event_parity_includes_the_cloudevent_trip(self):
        # Un evento trasferibile è in parità e il giro CloudEvents è
        # verificato.
        self.assertTrue(event_parity(_event()))
        # Un evento senza `dataschema` resta valido dentro Ryzhuk OS (come nella
        # 1.0): non è trasferibile, ma la parità interna è rispettata.
        not_transferable = EventEnvelope.new(
            event_type="ai.run.completed",
            source="ryzhuk-os",
            subject="missions/m_1",
            data={},
            correlation_id="m_1",
        )
        self.assertTrue(event_parity(not_transferable))
        with self.assertRaisesRegex(ContractValidationError, "dataschema"):
            not_transferable.to_cloudevent()
        # Un evento che perde informazione nel giro NON è in parità.
        lossy = EventEnvelope(
            id="x",
            event_type="a.b",
            source="src",
            subject="sub",
            time="t",
            data={},
            correlation_id="c",
            dataschema="rz.event.a_b/1.0",
        )
        self.assertTrue(event_parity(lossy))
        self.assertEqual(EventEnvelope.from_cloudevent(lossy.to_cloudevent()), lossy)


class TestGoldenExamplesAgainstSchema(unittest.TestCase):
    @unittest.skipUnless(HAS_JSONSCHEMA, "jsonschema non installato (extra dev)")
    def test_valid_examples_pass_and_round_trip_identically(self):
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        for name in VALID_EXAMPLES:
            payload = _load(name)
            errors = sorted(validator.iter_errors(payload), key=str)
            self.assertEqual([], errors, f"{name}: {[e.message for e in errors]}")
            self.assertEqual(
                EventEnvelope.from_cloudevent(payload).to_cloudevent(),
                payload,
                f"{name} non torna identico",
            )

    @unittest.skipUnless(HAS_JSONSCHEMA, "jsonschema non installato (extra dev)")
    def test_invalid_examples_fail_the_schema(self):
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        for name in INVALID_EXAMPLES:
            self.assertTrue(
                list(validator.iter_errors(_load(name))),
                f"{name} doveva essere respinto dallo schema",
            )


if __name__ == "__main__":
    unittest.main()
