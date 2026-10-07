"""T-018b2 (RFC-009 §3.2, Memory Curator Agent): rotte HTTP `POST
/api/memory/curate`, `GET /api/memory/review-queue`, `POST
/api/memory/review-queue/{id}/decide` - riservate al proprietario, coda
mascherata sui segreti, decisione firmata nel registro."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

from ryzhuk_os import memory_curator  # noqa: E402

GOOD_FACTORS = {
    "provenance": 1.0,
    "verification": 1.0,
    "relevance": 1.0,
    "completeness": 1.0,
    "novelty": 1.0,
    "authorization": 1.0,
    "outcome": 1.0,
}


def _ledger_has_ref(store, ref: str) -> bool:
    return any(
        f"[{ref}]" in (row.get("detail") or "") for row in store.ledger.read(500)
    )


class _FreshQueueMixin:
    """Una coda di revisione su un file sqlite temporaneo per prova: la coda
    reale del server e' un singolo `CURATOR_QUEUE` creato all'import di
    `server.py` (persistente per design, T-018b2), quindi va scambiata per
    prova - stessa convenzione di `context_builder.DB_PATH` in
    `test_context_builder_routes.py` - per non interferire fra prove/run."""

    def setUp(self):
        self._orig_queue = self.server_module.CURATOR_QUEUE
        tmp = Path(self.token_dir) / f"curator_{self._testMethodName}.sqlite3"
        self.server_module.CURATOR_QUEUE = memory_curator.ReviewQueue(tmp)
        self.addCleanup(self._restore_queue)

    def _restore_queue(self):
        self.server_module.CURATOR_QUEUE = self._orig_queue


class _OperatorMixin:
    """Crea un operatore (non proprietario) e ritorna il suo token di sessione."""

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


class TestCurateAuth(ServerCase, _OperatorMixin):
    def test_a_non_owner_is_refused_on_all_three_routes(self):
        session = self._operator_session("op_curate")

        status, _body = self.call(
            "POST",
            "/api/memory/curate",
            {"candidates": [{"level": "office", "scopeId": "web", "text": "prova"}]},
            token=session,
        )
        self.assertEqual(status, 403)

        status, _body = self.call("GET", "/api/memory/review-queue", token=session)
        self.assertEqual(status, 403)

        status, _body = self.call(
            "POST",
            "/api/memory/review-queue/qualsiasi/decide",
            {"action": "approve"},
            token=session,
        )
        self.assertEqual(status, 403)


class TestCurateCandidates(_FreshQueueMixin, ServerCase):
    def test_curate_on_explicit_candidates_queues_low_confidence(self):
        self.server_module._ensure_admin()
        status, body = self.call(
            "POST",
            "/api/memory/curate",
            {
                "candidates": [
                    {
                        "level": "office",
                        "scopeId": "web",
                        "text": "forse serve un rollback",
                        "confidence": 0.1,
                        "qualityFactors": GOOD_FACTORS,
                    }
                ]
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(body["queued"]), 1)
        self.assertEqual(body["queued"][0]["status"], "low_confidence")
        self.assertEqual(body["saved"], [])


class TestCurateExistingScope(_FreshQueueMixin, ServerCase):
    def test_curate_on_an_existing_level_scope_processes_every_active_memory(self):
        self.server_module._ensure_admin()
        self.call(
            "POST", "/api/memory/office/riscope", {"text": "prima nota", "title": "A"}
        )
        self.call(
            "POST",
            "/api/memory/office/riscope",
            {"text": "seconda nota, diversa", "title": "B"},
        )
        status, body = self.call(
            "POST", "/api/memory/curate", {"level": "office", "scopeId": "riscope"}
        )
        self.assertEqual(status, 200)
        processed = (
            len(body["saved"]) + len(body["queued"]) + len(body["discardedDuplicates"])
        )
        self.assertEqual(processed, 2)
        target_ids = {e["targetId"] for e in body["queued"]}
        self.assertTrue(target_ids)


class TestReviewQueueMasking(_FreshQueueMixin, ServerCase):
    def test_a_secret_candidate_is_masked_in_the_http_response(self):
        self.server_module._ensure_admin()
        secret_text = "la password è hunter2 per il server"
        self.call(
            "POST",
            "/api/memory/curate",
            {
                "candidates": [
                    {"level": "office", "scopeId": "segreti", "text": secret_text}
                ]
            },
        )
        status, body = self.call("GET", "/api/memory/review-queue?status=sensitive")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["queue"]), 1)
        entry = body["queue"][0]
        self.assertNotIn("hunter2", entry["candidate"]["text"])


class TestDecideRoute(_FreshQueueMixin, ServerCase):
    def test_decide_writes_a_resolvable_signed_ledger_row(self):
        self.server_module._ensure_admin()
        _status, curated = self.call(
            "POST",
            "/api/memory/curate",
            {
                "candidates": [
                    {
                        "level": "office",
                        "scopeId": "web",
                        "text": "forse manca un test di integrazione",
                        "confidence": 0.1,
                        "qualityFactors": GOOD_FACTORS,
                    }
                ]
            },
        )
        entry_id = curated["queued"][0]["id"]
        status, body = self.call(
            "POST", f"/api/memory/review-queue/{entry_id}/decide", {"action": "approve"}
        )
        self.assertEqual(status, 200)
        self.assertTrue(body["auditRef"])
        self.assertEqual(body["entry"]["status"], "approved")
        self.assertTrue(_ledger_has_ref(self.server_module.STORE, body["auditRef"]))

    def test_decide_on_an_unknown_id_is_404(self):
        self.server_module._ensure_admin()
        status, _body = self.call(
            "POST",
            "/api/memory/review-queue/id-inesistente/decide",
            {"action": "approve"},
        )
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
