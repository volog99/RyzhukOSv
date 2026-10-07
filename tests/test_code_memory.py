"""T-009 — RYZHUK Code Memory V1: validazione, reindex, ricerca a tre passi,
ranking, ciclo di vita, rifiuto dati sensibili, prestazioni."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

from ryzhuk_os.code_memory import (
    _yaml_scalar_dump,
    piece_from_yaml_text,
    rank_piece,
)
from ryzhuk_os.contracts.code_memory import CodePiece, CodePieceUsage
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.store import Store

DEFAULTS = {
    "asset_level": "A2",
    "status": "draft",
    "language": "python",
    "framework": "",
    "runtime": "",
    "project_scope": "shared",
    "contract_ids": [],
    "capability_ids": [],
    "search_keys": [],
    "facet_tags": [],
    "domain_tags": [],
    "customer_use_case_tags": [],
    "source_mode": "ryzhuk_generated",
    "owner_authorized": True,
    "reuse_level": "R2",
    "inputs": [],
    "outputs": [],
    "dependencies": [],
    "required_env": [],
    "files": [],
    "entrypoints": [],
    "tests": [],
    "test_status": "not_tested",
    "last_sandbox_result": "",
    "usage_count": 0,
    "success_count": 0,
    "known_failures": [],
    "adaptation_notes": "",
    "when_to_use": "",
    "when_not_to_use": "",
    "quality_score": 0,
    "token_saving_estimate": "",
    "visibility": "owner_private",
    "sensitive": False,
    "client_export_allowed": False,
    "client_import_instructions": "",
    "stable_api": False,
    "copy_paste_ready": False,
    "training_candidate": False,
    "training_approved": False,
    "last_reviewed": "",
}


def piece_yaml(piece_id: str, name: str, type_: str = "module", **overrides) -> str:
    fields = {
        "piece_id": piece_id,
        "name": name,
        "type": type_,
        **DEFAULTS,
        **overrides,
    }
    return "\n".join(f"{k}: {
            _yaml_scalar_dump(v)}" for k, v in fields.items()) + "\n"


def make_piece(
    piece_id: str, name: str, type_: str = "module", **overrides
) -> CodePiece:
    fields = {**DEFAULTS, **overrides}
    return CodePiece(piece_id=piece_id, name=name, type=type_, **fields)


class TestCodeMemoryValidation(unittest.TestCase):
    def test_valid_piece(self):
        piece = make_piece("rzcm.web.function.emit_event.v1", "emitEvent", "function")
        self.assertEqual(piece.piece_id, "rzcm.web.function.emit_event.v1")

    def test_invalid_id_format_rejected(self):
        with self.assertRaises(ContractValidationError):
            make_piece("not-a-valid-id", "x", "function")

    def test_invalid_type_rejected(self):
        with self.assertRaises(ContractValidationError):
            make_piece("rzcm.web.function.x.v1", "x", "not_a_type")

    def test_client_export_requires_non_private_visibility(self):
        with self.assertRaises(ContractValidationError):
            make_piece(
                "rzcm.web.function.x.v1",
                "x",
                "function",
                client_export_allowed=True,
                visibility="owner_private",
            )

    def test_reject_sensitive_email(self):
        with self.assertRaises(ContractValidationError):
            make_piece(
                "rzcm.web.function.x.v1",
                "x",
                "function",
                when_to_use="contatta il supporto a mario.rossi@example.com",
            )

    def test_reject_sensitive_secret_assignment(self):
        with self.assertRaises(ContractValidationError):
            make_piece(
                "rzcm.web.function.x.v1",
                "x",
                "function",
                adaptation_notes="usa api_key: sk-testabcdef1234567890",
            )

    def test_reject_sensitive_in_list_field(self):
        with self.assertRaises(ContractValidationError):
            make_piece(
                "rzcm.web.function.x.v1",
                "x",
                "function",
                search_keys=["foo@example.com"],
            )

    def test_usage_valid_and_invalid(self):
        usage = CodePieceUsage(
            piece_id="rzcm.web.function.x.v1",
            task_id="T-009",
            used_by_model="deepseek",
            reuse_again="yes",
        )
        self.assertEqual(usage.reuse_again, "yes")
        with self.assertRaises(ContractValidationError):
            CodePieceUsage(
                piece_id="rzcm.web.function.x.v1",
                task_id="T-009",
                used_by_model="deepseek",
                reuse_again="boh",
            )

    def test_piece_from_yaml_text_round_trip(self):
        text = piece_yaml(
            "rzcm.web.function.x.v1", "X", "function", language="typescript"
        )
        piece = piece_from_yaml_text(text)
        self.assertEqual(piece.language, "typescript")
        self.assertEqual(piece.type, "function")


class TestCodeMemoryStore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.path = Path(self.tmp) / "hub.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.root = Path(self.tmp) / "pieces"
        self.root.mkdir(parents=True, exist_ok=True)

    def _write(
        self, piece_id: str, name: str, type_: str = "module", **overrides
    ) -> None:
        folder = self.root / piece_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "piece.yml").write_text(
            piece_yaml(piece_id, name, type_, **overrides), encoding="utf-8"
        )

    def test_reindex_idempotent(self):
        self._write("rzcm.web.function.a.v1", "A", "function")
        self._write("rzcm.os.module.b.v1", "B", "module")
        first = self.store.code_memory.reindex(self.root)
        self.assertEqual(first["indexed"], 2)
        self.assertEqual(first["errors"], [])
        second = self.store.code_memory.reindex(self.root)
        self.assertEqual(second["indexed"], 2)
        self.assertEqual(second["removed"], 0)
        self.assertEqual(len(self.store.code_memory.all_pieces()), 2)
        registry = self.root.parent / "registry.md"
        self.assertTrue(registry.exists())
        self.assertIn("rzcm.web.function.a.v1", registry.read_text(encoding="utf-8"))

    def test_reindex_removes_stale_pieces(self):
        self._write("rzcm.web.function.a.v1", "A", "function")
        self.store.code_memory.reindex(self.root)
        self.assertEqual(len(self.store.code_memory.all_pieces()), 1)
        for child in self.root.iterdir():
            for f in child.iterdir():
                f.unlink()
            child.rmdir()
        result = self.store.code_memory.reindex(self.root)
        self.assertEqual(result["indexed"], 0)
        self.assertEqual(result["removed"], 1)
        self.assertEqual(len(self.store.code_memory.all_pieces()), 0)

    def test_reindex_skips_sensitive_piece_but_keeps_others(self):
        self._write("rzcm.web.function.a.v1", "A", "function")
        folder = self.root / "rzcm.web.function.bad.v1"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "piece.yml").write_text(
            piece_yaml(
                "rzcm.web.function.bad.v1",
                "Bad",
                "function",
                when_to_use="scrivi a admin@example.com",
            ),
            encoding="utf-8",
        )
        result = self.store.code_memory.reindex(self.root)
        self.assertEqual(result["indexed"], 1)
        self.assertEqual(len(result["errors"]), 1)

    def test_three_step_search_metadata_narrows_before_text(self):
        self._write(
            "rzcm.web.component.checkout.v1",
            "Checkout",
            "component",
            framework="react",
            when_to_use="integrazione webhook stripe pagamenti",
        )
        self._write(
            "rzcm.web.adapter.stripe.v1",
            "Stripe adapter",
            "adapter",
            framework="react",
            when_to_use="integrazione webhook stripe pagamenti",
        )
        self.store.code_memory.reindex(self.root)
        # Le due schede condividono lo stesso testo: solo il filtro sui
        # metadati (passo 1) puo' distinguerle prima della FTS (passo 2).
        results = self.store.code_memory.search({"type": "component"}, "webhook stripe")
        ids = [r["pieceId"] for r in results]
        self.assertIn("rzcm.web.component.checkout.v1", ids)
        self.assertNotIn("rzcm.web.adapter.stripe.v1", ids)

    def test_search_caps_at_five_results(self):
        for i in range(8):
            self._write(f"rzcm.web.function.f{i}.v1", f"F{i}", "function")
        self.store.code_memory.reindex(self.root)
        results = self.store.code_memory.search({}, "")
        self.assertLessEqual(len(results), 5)

    def test_lifecycle_transitions(self):
        self._write("rzcm.web.function.a.v1", "A", "function", status="draft")
        self.store.code_memory.reindex(self.root)
        piece_id = "rzcm.web.function.a.v1"
        updated = self.store.code_memory.transition(piece_id, "sandboxed")
        self.assertEqual(updated["status"], "sandboxed")
        with self.assertRaises(ContractValidationError):
            self.store.code_memory.transition(piece_id, "approved")
        self.store.code_memory.transition(piece_id, "tested")
        approved = self.store.code_memory.transition(piece_id, "approved")
        self.assertEqual(approved["status"], "approved")
        with self.assertRaises(ContractValidationError):
            self.store.code_memory.transition(piece_id, "draft")

    def test_usage_updates_counts(self):
        self._write("rzcm.web.function.a.v1", "A", "function")
        self.store.code_memory.reindex(self.root)
        usage = CodePieceUsage(
            piece_id="rzcm.web.function.a.v1",
            task_id="T-100",
            used_by_model="deepseek",
            reuse_again="yes",
        )
        updated = self.store.code_memory.record_usage(usage)
        self.assertEqual(updated["usage_count"], 1)
        self.assertEqual(updated["success_count"], 1)
        self.assertEqual(
            len(self.store.code_memory.usage_history("rzcm.web.function.a.v1")), 1
        )

    def test_seven_queries(self):
        self._write(
            "rzcm.web.feature.booking.v1",
            "Booking",
            "full_feature",
            customer_use_case_tags=["booking"],
            status="approved",
        )
        self._write(
            "rzcm.web.component.form.v1",
            "Form",
            "component",
            domain_tags=["forms"],
            framework="react",
            client_export_allowed=True,
            visibility="customer_safe",
        )
        self._write(
            "rzcm.os.test.golden_eval.v1",
            "Golden eval test",
            "test",
            language="python",
            framework="pytest",
            domain_tags=["evaluation"],
        )
        self._write(
            "rzcm.os.adapter.cloudevent.v1",
            "CloudEvent adapter",
            "adapter",
            runtime="python",
            search_keys=["cloudevents"],
            status="approved",
        )
        self._write(
            "rzcm.os.error_fix.timeout.v1",
            "Fix timeout",
            "error_fix",
            language="python",
            when_to_use="TimeoutError durante la chiamata al gateway",
        )
        self.store.code_memory.reindex(self.root)
        cm = self.store.code_memory
        self.assertEqual(
            cm.find_exact_piece("rzcm.web.feature.booking.v1")["pieceId"],
            "rzcm.web.feature.booking.v1",
        )
        self.assertTrue(
            any(
                c["pieceId"] == "rzcm.web.feature.booking.v1"
                for c in cm.find_feature_pack(use_case="booking")
            )
        )
        self.assertTrue(
            any(
                c["pieceId"] == "rzcm.web.component.form.v1"
                for c in cm.find_component(domain="forms")
            )
        )
        self.assertTrue(
            any(
                c["pieceId"] == "rzcm.os.test.golden_eval.v1"
                for c in cm.find_test_template(language="python", framework="pytest")
            )
        )
        self.assertTrue(
            any(
                c["pieceId"] == "rzcm.os.adapter.cloudevent.v1"
                for c in cm.find_adapter(provider="cloudevents")
            )
        )
        self.assertTrue(
            any(
                c["pieceId"] == "rzcm.os.error_fix.timeout.v1"
                for c in cm.find_error_fix(error_signature="TimeoutError")
            )
        )
        self.assertTrue(
            any(
                c["pieceId"] == "rzcm.web.component.form.v1"
                for c in cm.find_customer_safe_assets()
            )
        )

    def test_performance_500_pieces(self):
        for i in range(500):
            self._write(
                f"rzcm.web.function.perf{i}.v1",
                f"Perf {i}",
                "function",
                when_to_use=f"gestisce il caso {i} di normalizzazione dati",
            )
        self.store.code_memory.reindex(self.root)
        started = time.time()
        results = self.store.code_memory.search(
            {"type": "function"}, "normalizzazione dati"
        )
        elapsed = time.time() - started
        self.assertLess(elapsed, 1.0)
        self.assertLessEqual(len(results), 5)


class TestRanking(unittest.TestCase):
    def test_approved_and_tested_outranks_draft(self):
        strong = {
            "status": "approved",
            "test_status": "passing",
            "usage_count": 4,
            "success_count": 4,
            "dependencies": [],
            "adaptation_notes": "",
            "last_reviewed": "2026-09-27",
            "contract_ids": [],
            "framework": "",
        }
        weak = {
            "status": "draft",
            "test_status": "not_tested",
            "usage_count": 0,
            "success_count": 0,
            "dependencies": ["a", "b", "c", "d", "e", "f"],
            "adaptation_notes": "richiede riscrittura quasi completa " * 4,
            "last_reviewed": "",
            "contract_ids": [],
            "framework": "",
        }
        self.assertGreater(rank_piece(strong), rank_piece(weak))
        self.assertGreaterEqual(rank_piece(strong), 80)
        self.assertLess(rank_piece(weak), 40)


class TestCodeMemoryRoot(unittest.TestCase):
    """T-009b: niente piu' euristica sul disco (correzione al requisito 2 di
    RFC-006). Ordine: impostazione `code_memory_root` -> variabile d'ambiente
    `RYZHUK_OS_CODE_MEMORY_ROOT` -> nessuna radice (mai indovinata)."""

    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.store = Store(Path(self.tmp) / "hub.sqlite3")
        self.addCleanup(self.store.close)
        self._env_backup = os.environ.pop("RYZHUK_OS_CODE_MEMORY_ROOT", None)
        self.addCleanup(self._restore_env)

    def _restore_env(self) -> None:
        if self._env_backup is not None:
            os.environ["RYZHUK_OS_CODE_MEMORY_ROOT"] = self._env_backup
        else:
            os.environ.pop("RYZHUK_OS_CODE_MEMORY_ROOT", None)

    def test_the_setting_wins_when_valued(self):
        self.store.set_setting("code_memory_root", "/tmp/from-setting")
        os.environ["RYZHUK_OS_CODE_MEMORY_ROOT"] = "/tmp/from-env"
        self.assertEqual(self.store.code_memory_root(), Path("/tmp/from-setting"))

    def test_the_env_var_is_the_fallback_when_the_setting_is_empty(self):
        os.environ["RYZHUK_OS_CODE_MEMORY_ROOT"] = "/tmp/from-env"
        self.assertEqual(self.store.code_memory_root(), Path("/tmp/from-env"))

    def test_no_root_configured_means_none_never_a_guessed_folder(self):
        self.assertIsNone(self.store.code_memory_root())


if __name__ == "__main__":
    unittest.main()
