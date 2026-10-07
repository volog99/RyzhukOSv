"""T-043a, passo c: regola di promozione a `stable` e regola inversa (`recovery`)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ryzhuk_os import local_model_profile as lmp  # noqa: E402
from ryzhuk_os import role_eval  # noqa: E402

PID = "qwen2-5-coder-7b"


class _Ledger:
    def __init__(self):
        self.entries: list[dict] = []

    def write(self, **kwargs):
        self.entries.append(kwargs)


class _Contracts:
    def __init__(self):
        self.events: list = []

    def append_event(self, event):
        self.events.append(event)


class _Store:
    """Il minimo che `local_model_profile._audit` usa: registro e eventi."""

    def __init__(self):
        self.ledger = _Ledger()
        self.contracts = _Contracts()


def _snapshot(directory: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(directory)): p.read_bytes()
        for p in sorted(directory.rglob("*.json"))
    }


def _ask_all(rows_by_q):
    return lambda model, question, **_kw: " ".join(
        g.split("|")[0].strip() for g in rows_by_q[question]["must_include_any_of_each"]
    )


class PromotionCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.profiles = self.tmp / "profiles"
        self.reports = self.tmp / "reports"
        self.store = _Store()
        self._save(min_score=0.8)

    def _save(self, **quality) -> dict:
        current = lmp.get_profile(PID, self.profiles) or {
            "id": PID,
            "ollama_tag": "qwen2.5-coder:7b",
            "enabled": True,
            "roles": {"assigned": ["code", "router"]},
            "generation": {},
            "limits": {},
        }
        return lmp.save_profile(
            {**current, "quality": {**(current.get("quality") or {}), **quality}},
            dest_dir=self.profiles,
        )

    def _report(self, role="code", perfect=True, **kwargs) -> Path:
        rows = {r["question"]: r for r in role_eval.load_set(role)}
        ask = _ask_all(rows) if perfect else (lambda *a, **k: "")
        report = role_eval.run_role_eval(
            PID,
            role,
            ask=ask,
            dest_dir=self.profiles,
            reports_dir=self.reports,
            **kwargs,
        )
        return Path(report["reportPath"])

    def _promote(self, path, approved=True, **kwargs):
        return role_eval.promote_to_stable(
            PID,
            "code",
            path,
            approved,
            dest_dir=self.profiles,
            store=self.store,
            actor="proprietario",
            **kwargs,
        )

    def _assert_rejected(self, path, message, **kwargs):
        before = _snapshot(self.profiles)
        entries = len(self.store.ledger.entries)
        with self.assertRaises(role_eval.PromotionError) as ctx:
            self._promote(path, **kwargs)
        self.assertIn(message, str(ctx.exception))
        self.assertEqual(_snapshot(self.profiles), before)  # bit per bit
        self.assertEqual(len(self.store.ledger.entries), entries)

    # (i) senza approvazione
    def test_rejects_without_owner_approval(self):
        path = self._report()
        for approved in (False, None, "yes", 1):
            self._assert_rejected(path, "approvazione esplicita", approved=approved)

    # (ii) punteggio sotto min_score
    def test_rejects_score_below_min_score(self):
        path = self._report(perfect=False)
        self._assert_rejected(path, "sotto la soglia")

    def test_accepts_score_equal_to_min_score(self):
        self._save(min_score=1.0)
        saved = self._promote(self._report())
        self.assertEqual(saved["quality"]["status"], "stable")

    # (iii) min_score = 0
    def test_rejects_min_score_zero(self):
        self._save(min_score=0)
        self._assert_rejected(self._report(), "soglia minima esplicita")

    # (iv) tutto valido: stable, nuova revisione, audit, ritorno indietro
    def test_promotes_writes_audit_and_rolls_back(self):
        path = self._report()
        before = lmp.get_profile(PID, self.profiles)
        before_bytes = (self.profiles / f"{PID}.json").read_bytes()
        saved = self._promote(path)
        report = role_eval.read_report(path)
        self.assertEqual(saved["quality"]["status"], "stable")
        self.assertEqual(saved["quality"]["eval_set_id"], report["evalSetId"])
        self.assertEqual(saved["quality"]["last_evaluation"], report["generatedAt"])
        self.assertEqual(saved["revision"], before["revision"] + 1)
        self.assertEqual(lmp.get_profile(PID, self.profiles), saved)
        # audit: registro firmato + evento
        self.assertEqual(
            self.store.ledger.entries[-1]["action"], "local_model_profile.saved"
        )
        self.assertEqual(self.store.ledger.entries[-1]["actor"], "proprietario")
        self.assertIn(
            "approvato dal proprietario", self.store.ledger.entries[-1]["why"]
        )
        self.assertEqual(len(self.store.contracts.events), 1)
        # ritorno indietro: ripristina bit per bit lo stato precedente
        restored = lmp.rollback_profile(PID, self.profiles, store=self.store)
        self.assertEqual(restored, before)
        self.assertEqual((self.profiles / f"{PID}.json").read_bytes(), before_bytes)
        self.assertEqual(
            lmp.get_profile(PID, self.profiles)["quality"]["status"], "candidate"
        )

    # altri rifiuti di validita' del report
    def test_rejects_wrong_role_report(self):
        self._assert_rejected(self._report(role="router"), "ruolo 'router'")

    def test_rejects_role_not_assigned(self):
        path = self._report()
        with self.assertRaises(role_eval.PromotionError):
            role_eval.promote_to_stable(
                PID, "vision", path, True, dest_dir=self.profiles
            )

    def test_rejects_blocked_report(self):
        current = lmp.get_profile(PID, self.profiles)
        lmp.save_profile(
            {**current, "roles": {"assigned": ["code", "router", "vision"]}},
            dest_dir=self.profiles,
        )
        blocked = role_eval.run_role_eval(
            PID, "vision", dest_dir=self.profiles, reports_dir=self.reports
        )
        before = _snapshot(self.profiles)
        with self.assertRaises(role_eval.PromotionError) as ctx:
            role_eval.promote_to_stable(
                PID, "vision", blocked["reportPath"], True, dest_dir=self.profiles
            )
        self.assertIn("non completata", str(ctx.exception))
        self.assertEqual(_snapshot(self.profiles), before)

    def test_rejects_stale_report(self):
        path = self._report()
        later = datetime.now(timezone.utc) + timedelta(hours=200)
        self._assert_rejected(path, "troppo vecchio", now=later)
        # con un massimo piu' largo passa
        self.assertEqual(
            self._promote(path, now=later, max_age_hours=300)["quality"]["status"],
            "stable",
        )

    def test_rejects_report_from_the_future(self):
        path = self._report()
        earlier = datetime.now(timezone.utc) - timedelta(hours=5)
        self._assert_rejected(path, "nel futuro", now=earlier)

    def test_rejects_when_profile_changed_after_evaluation(self):
        path = self._report()
        # nuova revisione: la valutazione e' di quella prima
        self._save(min_score=0.5)
        self._assert_rejected(path, "profilo e' cambiato")

    def test_rejects_when_set_changed_after_evaluation(self):
        path = self._report()
        sets = self.tmp / "sets"
        sets.mkdir()
        (sets / "code.jsonl").write_text("{}\n", encoding="utf-8")
        self._assert_rejected(path, "set di prova e' cambiato", sets_dir=sets)

    def test_rejects_tampered_or_invalid_report(self):
        path = self._report()
        data = json.loads(path.read_text(encoding="utf-8"))
        data["average"] = 7
        path.write_text(json.dumps(data), encoding="utf-8")
        self._assert_rejected(path, "report non valido")
        with self.assertRaises(role_eval.RoleEvalError):
            self._promote(self.tmp / "manca.json")

    def test_rejects_other_models_report(self):
        path = self._report()
        data = json.loads(path.read_text(encoding="utf-8"))
        data["model"] = "altro:1b"
        path.write_text(json.dumps(data), encoding="utf-8")
        self._assert_rejected(path, "non e' di questo profilo")

    # criterio 5: regola inversa
    def test_stable_below_threshold_goes_to_recovery(self):
        self._promote(self._report())
        self.assertEqual(
            lmp.get_profile(PID, self.profiles)["quality"]["status"], "stable"
        )
        bad = role_eval.run_role_eval(
            PID,
            "code",
            ask=lambda *a, **k: "",
            dest_dir=self.profiles,
            reports_dir=self.reports,
        )
        saved = role_eval.register_evaluation(
            bad, dest_dir=self.profiles, store=self.store, actor="sistema"
        )
        self.assertIsNotNone(saved)
        self.assertEqual(saved["quality"]["status"], "recovery")
        self.assertNotEqual(saved["quality"]["status"], "disabled")
        self.assertEqual(saved["quality"]["last_evaluation"], bad["generatedAt"])
        self.assertIn("stable -> recovery", self.store.ledger.entries[-1]["why"])

    def test_register_leaves_other_cases_untouched(self):
        bad = role_eval.run_role_eval(
            PID,
            "code",
            ask=lambda *a, **k: "",
            dest_dir=self.profiles,
            reports_dir=self.reports,
        )
        before = _snapshot(self.profiles)
        # candidate + sotto soglia: nessun cambiamento
        self.assertIsNone(role_eval.register_evaluation(bad, dest_dir=self.profiles))
        self.assertEqual(_snapshot(self.profiles), before)
        # stable ma sopra soglia: nessun cambiamento
        self._promote(self._report())
        before = _snapshot(self.profiles)
        good = role_eval.read_report(self._report())
        self.assertIsNone(role_eval.register_evaluation(good, dest_dir=self.profiles))
        self.assertEqual(_snapshot(self.profiles), before)
        # stable per 'code', valutazione fallita di un altro ruolo: resta
        # stable
        bad_router = role_eval.run_role_eval(
            PID,
            "router",
            ask=lambda *a, **k: "",
            dest_dir=self.profiles,
            reports_dir=self.reports,
        )
        self.assertIsNone(
            role_eval.register_evaluation(bad_router, dest_dir=self.profiles)
        )
        self.assertEqual(
            lmp.get_profile(PID, self.profiles)["quality"]["status"], "stable"
        )


if __name__ == "__main__":
    unittest.main()
