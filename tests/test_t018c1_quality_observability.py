"""Prove per T-018c1 (RFC-009 SS3.5-SS3.6): i gap P0 di Evaluation & Quality
Center e Observability AI — mai i moduli interi, solo le lacune indicate.

Una prova per requisito:
  1. eval_type validato (POST), filtrato (GET) e migrato (righe esistenti -> general)
  2. POST /api/evaluations/promote instrada per artifactType e blocca su regressione
  3. ogni riga OTLP (telemetry.build_otlp) porta un rz.event.kind valido
  4. GET /api/observability/events filtra per kind/risk_level e rispetta il limite
"""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path

from ryzhuk_os import telemetry
from ryzhuk_os.store import EVENT_KINDS, Store
from tests.test_ryzhuk_os import ServerCase


def _tmp_path() -> Path:
    return Path(tempfile.mkdtemp()) / "hub.sqlite3"


class TestEvalTypeMigration(unittest.TestCase):
    """Requisito 1 (parte migrazione): una riga di `evaluations` scritta da uno
    schema pre-T-018c1 (nessuna colonna `eval_type`) diventa 'general' quando
    lo store si apre, senza perdere nulla del resto della riga."""

    def test_a_pre_existing_evaluation_row_migrates_to_general(self):
        path = _tmp_path()
        legacy = sqlite3.connect(str(path))
        legacy.execute(
            "CREATE TABLE evaluations (id TEXT PRIMARY KEY, at REAL NOT NULL,"
            " state TEXT NOT NULL DEFAULT 'in corso', tasks INTEGER NOT NULL DEFAULT 0,"
            " agents TEXT NOT NULL DEFAULT '[]', results TEXT NOT NULL DEFAULT '[]',"
            " finished_at REAL DEFAULT 0)"
        )
        legacy.execute(
            "INSERT INTO evaluations (id, at, tasks, agents) VALUES (?, ?, ?, ?)",
            ("legacy1", 1000.0, 3, '["Dora"]'),
        )
        legacy.commit()
        legacy.close()

        store = Store(path)
        try:
            row = store.evaluation("legacy1")
            self.assertIsNotNone(row, "la riga pre-esistente non deve sparire")
            self.assertEqual(row["evalType"], "general")
            self.assertEqual(row["tasks"], 3)  # migrazione non distruttiva
            self.assertEqual(row["agents"], ["Dora"])
        finally:
            store.close()


class TestSpanEventKindMigration(unittest.TestCase):
    """Requisito 3 (parte migrazione): righe `spans` scritte prima di questo
    incarico derivano `event_kind` da `kind`, mai un valore inventato."""

    def test_legacy_spans_get_a_derived_event_kind(self):
        path = _tmp_path()
        legacy = sqlite3.connect(str(path))
        legacy.execute(
            "CREATE TABLE spans (id TEXT PRIMARY KEY, trace_id TEXT NOT NULL,"
            " parent_id TEXT NOT NULL DEFAULT '', at REAL NOT NULL,"
            " kind TEXT NOT NULL DEFAULT 'modello', name TEXT DEFAULT '',"
            " agent_id TEXT DEFAULT '', agent_name TEXT DEFAULT '', model TEXT DEFAULT '',"
            " input TEXT DEFAULT '', output TEXT DEFAULT '', tokens_in INTEGER DEFAULT 0,"
            " tokens_out INTEGER DEFAULT 0, cost_usd REAL DEFAULT 0, ms INTEGER DEFAULT 0,"
            " error TEXT DEFAULT '', thread TEXT DEFAULT '')"
        )
        rows = [
            ("s-modello", "traccia1", "modello"),
            ("s-strumenti", "traccia1", "strumenti"),
            ("s-traccia", "traccia1", "traccia"),
            ("s-boh", "traccia1", "qualcosa-di-mai-visto"),
        ]
        for span_id, trace_id, kind in rows:
            legacy.execute(
                "INSERT INTO spans (id, trace_id, at, kind) VALUES (?, ?, ?, ?)",
                (span_id, trace_id, 1000.0, kind),
            )
        legacy.commit()
        legacy.close()

        store = Store(path)
        try:
            by_id = {s["id"]: s for s in store.spans_for_trace("traccia1")}
            self.assertEqual(by_id["s-modello"]["eventKind"], "model_call")
            self.assertEqual(by_id["s-strumenti"]["eventKind"], "tool_call")
            self.assertEqual(by_id["s-traccia"]["eventKind"], "other")
            self.assertEqual(by_id["s-boh"]["eventKind"], "other")
            for s in by_id.values():
                self.assertIn(s["eventKind"], EVENT_KINDS)
        finally:
            store.close()


class TestEvalTypeHttp(ServerCase):
    """Requisito 1 (API): validazione su POST, filtro su GET."""

    def test_post_evaluations_rejects_an_unknown_eval_type(self):
        status, body = self.call(
            "POST",
            "/api/evaluations",
            {"agentIds": [], "evalType": "non-esiste"},
        )
        self.assertEqual(status, 400)
        self.assertIn("eval_type", body.get("error", ""))

    def test_get_evaluations_filters_by_eval_type(self):
        self.server_module.STORE.add_evaluation(2, ["Dora"], "coding")
        self.server_module.STORE.add_evaluation(1, ["Dora"], "voice")
        status, coding_only = self.call("GET", "/api/evaluations?eval_type=coding")
        self.assertEqual(status, 200)
        self.assertTrue(coding_only["evaluations"])
        self.assertTrue(
            all(e["evalType"] == "coding" for e in coding_only["evaluations"])
        )
        status, all_evs = self.call("GET", "/api/evaluations")
        self.assertEqual(status, 200)
        self.assertTrue(
            any(e["evalType"] == "voice" for e in all_evs["evaluations"]),
            "senza filtro devono comparire anche i tipi diversi da 'coding'",
        )


class TestPromoteHttp(ServerCase):
    """Requisito 2: l'endpoint unificato instrada per tipo di artefatto e
    blocca la promozione su una regressione critica, senza duplicare la
    logica di `_model_promote`/`_governor_propose`."""

    def test_unknown_artifact_type_is_refused(self):
        status, body = self.call(
            "POST", "/api/evaluations/promote", {"artifactType": "boh"}
        )
        self.assertEqual(status, 400)
        self.assertIn("artifactType", body.get("error", ""))

    def test_model_promotion_routes_to_the_existing_model_path(self):
        self.server_module._ensure_admin()
        self.call(
            "POST",
            "/api/model/candidate",
            {"id": "t018c1-m1", "hash": "h1", "kind": "lora"},
        )
        status, body = self.call(
            "POST",
            "/api/evaluations/promote",
            {"artifactType": "model", "hash": "h1"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["slots"]["stable"], "t018c1-m1")

    def test_a_critical_regression_blocks_the_model_promotion(self):
        self.server_module._ensure_admin()
        self.call(
            "POST",
            "/api/model/candidate",
            {"id": "t018c1-m2", "hash": "h2", "kind": "lora"},
        )
        status, body = self.call(
            "POST",
            "/api/evaluations/promote",
            {
                "artifactType": "model",
                "hash": "h2",
                "stableBenchmarks": {"acl": 0.9},
                # regressione su un benchmark critico
                "candidateBenchmarks": {"acl": 0.5},
            },
        )
        self.assertEqual(status, 409)
        self.assertIn("acl", body.get("criticalRegressions", {}))
        # Bloccata anche a livello di stato: lo slot candidate non e' salito a
        # stable.
        state = self.server_module.model_service.state()
        self.assertNotEqual(state["slots"].get("stable"), "t018c1-m2")

    def test_proposal_routes_to_the_existing_governor_path(self):
        status, body = self.call(
            "POST",
            "/api/evaluations/promote",
            {"artifactType": "proposal", "objective": "migliora la latenza del router"},
        )
        self.assertEqual(status, 200)
        self.assertIn("decision", body)
        self.assertIn("proposal", body)


class TestOtelEventKind(unittest.TestCase):
    """Requisito 3: ogni riga esportata OTLP porta un `rz.event.kind` valido."""

    def test_every_exported_row_carries_a_valid_event_kind(self):
        store = Store(_tmp_path())
        try:
            store.add_span(trace_id="tr1", span_id="tr1", kind="traccia", name="Dora")
            store.add_span(trace_id="tr1", parent_id="tr1", kind="modello", name="Dora")
            store.add_span(
                trace_id="tr1", parent_id="tr1", kind="strumenti", name="strumenti"
            )
            payload = telemetry.build_otlp(store, 50)
            spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
            self.assertTrue(spans)
            for span in spans:
                kinds = [
                    a["value"]["stringValue"]
                    for a in span["attributes"]
                    if a["key"] == "rz.event.kind"
                ]
                self.assertEqual(len(kinds), 1, "esattamente un rz.event.kind per riga")
                self.assertIn(kinds[0], EVENT_KINDS)
        finally:
            store.close()


class TestObservabilityEventsHttp(ServerCase):
    """Requisito 4: filtro lato database per kind/risk_level, limite massimo."""

    def _seed(self):
        store = self.server_module.STORE
        trace_id = "ev-tr-" + uuid.uuid4().hex[:8]
        store.add_span(
            trace_id=trace_id, kind="traccia", name="Dora", event_kind="other"
        )
        store.add_span(
            trace_id=trace_id,
            kind="modello",
            name="Dora",
            event_kind="model_call",
            risk_level="low",
        )
        store.add_span(
            trace_id=trace_id,
            kind="strumenti",
            name="strumenti",
            event_kind="tool_call",
            risk_level="high",
            error="boom",
        )

    def test_filters_by_kind_and_risk_level(self):
        self._seed()
        status, body = self.call("GET", "/api/observability/events?kind=model_call")
        self.assertEqual(status, 200)
        self.assertTrue(body["events"])
        self.assertTrue(all(e["eventKind"] == "model_call" for e in body["events"]))

        status, body = self.call("GET", "/api/observability/events?risk_level=high")
        self.assertEqual(status, 200)
        self.assertTrue(body["events"])
        self.assertTrue(all(e["riskLevel"] == "high" for e in body["events"]))

    def test_limit_is_respected_and_capped(self):
        self._seed()
        status, body = self.call("GET", "/api/observability/events?limit=1")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["events"]), 1)
        # Un limite fuori scala non legge la tabella intera: resta sotto il
        # tetto.
        status, body = self.call("GET", "/api/observability/events?limit=999999")
        self.assertEqual(status, 200)
        self.assertLessEqual(len(body["events"]), 500)

    def test_since_and_bad_since_are_handled(self):
        self._seed()
        status, _ = self.call("GET", "/api/observability/events?since=9999999999")
        self.assertEqual(status, 200)
        status, body = self.call("GET", "/api/observability/events?since=non-un-numero")
        self.assertEqual(status, 400)
        self.assertIn("since", body.get("error", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
