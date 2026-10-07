"""T-044a: ciclo osserva -> propone -> sperimenta -> applica -> annulla (RFC-011 §3.6).

Nessuna rete: `ask` e' finto, profili e dati in cartelle temporanee."""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ryzhuk_os import local_model_profile as lmp  # noqa: E402
from ryzhuk_os import role_eval, team_dev  # noqa: E402

PID = "qwen2-5-coder-7b"
ROWS = role_eval.load_set("code")
ORDER = {r["question"]: i for i, r in enumerate(ROWS)}


def _correct(question: str) -> str:
    row = ROWS[ORDER[question]]
    return " ".join(g.split("|")[0].strip() for g in row["must_include_any_of_each"])


def make_ask(base: float, cand: float, *, cand_sleep: float = 0.0, cand_fail: int = 0):
    """Risponde giusto alle prime `frac` domande; `param_overrides` presente = candidato."""
    calls: list[dict | None] = []

    def ask(model, question, *, base_url, param_overrides=None):
        calls.append(param_overrides)
        index = ORDER[question]
        if param_overrides:
            if cand_sleep:
                time.sleep(cand_sleep)
            if index < cand_fail:
                raise httpx.ReadTimeout("lento")
            return _correct(question) if index < int(len(ROWS) * cand) else "zzz"
        return _correct(question) if index < int(len(ROWS) * base) else "zzz"

    ask.calls = calls  # type: ignore[attr-defined]
    return ask


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.dest = tmp / "local_models"
        self.data = tmp / "team_dev"
        self.reports = tmp / "reports"
        self.ledger: list[dict] = []
        outer = self

        class _Ledger:
            def write(self, **kw):
                outer.ledger.append(kw)

        class _Store:
            ledger = _Ledger()

        self.store = _Store()
        self.save_profile()

    def save_profile(self, **changes) -> dict:
        current = lmp.get_profile(PID, self.dest) or {
            "id": PID,
            "ollama_tag": "qwen2.5-coder:7b",
            "enabled": True,
            "roles": {"assigned": ["code"]},
            "generation": {"num_ctx": 8192},
            "limits": {},
            "quality": {"min_score": 0.8},
        }
        return lmp.save_profile({**current, **changes}, dest_dir=self.dest)

    def profile_bytes(self) -> bytes:
        return (self.dest / f"{PID}.json").read_bytes()

    def settings(self, **changes) -> dict:
        return team_dev.save_settings(
            {"enabled": True, **changes}, self.data, store=self.store, actor="test"
        )

    def evaluate(self, ask, **kw):
        return role_eval.run_role_eval(
            PID, "code", ask=ask, dest_dir=self.dest, reports_dir=self.reports, **kw
        )

    def observe(self, **kw):
        return team_dev.observe_team(
            dest_dir=self.dest, data_dir=self.data, reports_dir=self.reports, **kw
        )

    def propose(self, **kw):
        return team_dev.propose_changes(
            dest_dir=self.dest, data_dir=self.data, reports_dir=self.reports, **kw
        )

    def experiment(self, proposal_id, ask, **kw):
        return team_dev.run_experiment(
            proposal_id,
            ask=ask,
            dest_dir=self.dest,
            data_dir=self.data,
            store=self.store,
            **kw,
        )

    def weak_proposals(self) -> list[dict]:
        self.evaluate(make_ask(0.5, 0.5))  # media 0.5 < 0.8
        return self.propose()["created"]

    def experimented(self, base=0.5, cand=0.9, **kw) -> dict:
        proposal = self.weak_proposals()[0]
        self.settings()
        return self.experiment(proposal["id"], make_ask(base, cand), **kw)

    def flags(self, role="code"):
        for r in self.observe()["roles"]:
            if r["role"] == role:
                return r["profiles"][0]["flags"]
        return None


class SettingsTest(Fixture):
    def test_defaults_are_safe(self):
        s = team_dev.get_settings(self.data)
        self.assertIs(s["enabled"], False)
        self.assertEqual(s["max_experiment_minutes"], 20)
        self.assertIsNone(s["gpu_window"])
        self.assertEqual(
            s["param_grid"], {"num_ctx": [4096, 8192, 12288], "think": [False, True]}
        )
        self.assertEqual(
            (s["min_gain"], s["max_duration_ratio"], s["stale_days"]), (0.03, 2.0, 7)
        )
        self.assertEqual(team_dev.validate_settings(s), [])

    def test_save_validates_and_records(self):
        saved = self.settings(gpu_window={"start": "22:00", "end": "06:00"})
        self.assertEqual(
            team_dev.get_settings(self.data)["gpu_window"], saved["gpu_window"]
        )
        self.assertEqual(self.ledger[-1]["action"], "team_dev.settings_saved")
        before = (self.data / "settings.json").read_bytes()
        for bad in (
            {"min_gain": 2},
            {"max_duration_ratio": 0.5},
            {"gpu_window": {"start": "10:00", "end": "10:00"}},
            {"gpu_window": {"start": "25:00", "end": "10:00"}},
            {"param_grid": {"temperature": [0.1]}},
            {"param_grid": {"num_ctx": []}},
            {"surprise": 1},
        ):
            with self.assertRaises(team_dev.TeamDevError, msg=bad):
                team_dev.save_settings(bad, self.data)
        self.assertEqual((self.data / "settings.json").read_bytes(), before)

    def test_gpu_window(self):
        window = {"start": "22:00", "end": "06:00"}

        def at(h, m=0):
            return datetime(2026, 9, 30, h, m)  # noqa: E731

        self.assertTrue(team_dev.in_gpu_window(None, at(12)))
        self.assertTrue(team_dev.in_gpu_window(window, at(23)))
        self.assertTrue(team_dev.in_gpu_window(window, at(5, 59)))
        self.assertFalse(team_dev.in_gpu_window(window, at(6)))
        self.assertFalse(team_dev.in_gpu_window(window, at(12)))
        day = {"start": "09:00", "end": "17:00"}
        self.assertTrue(team_dev.in_gpu_window(day, at(9)))
        self.assertFalse(team_dev.in_gpu_window(day, at(17)))


class ObserveTest(Fixture):
    def test_weak_role_is_flagged(self):
        self.evaluate(make_ask(0.5, 0.5))
        obs = self.observe()
        self.assertEqual(team_dev.validate_observation(obs), [])
        entry = obs["roles"][0]["profiles"][0]
        self.assertEqual(entry["flags"], ["weak"])
        self.assertLess(entry["gap"], 0)
        self.assertEqual(entry["latest"]["profileRevision"], 1)
        self.assertEqual(
            obs["attention"], [{"role": "code", "profileId": PID, "flags": ["weak"]}]
        )

    def test_healthy_role_has_no_flags(self):
        self.evaluate(make_ask(1.0, 1.0))
        self.assertEqual(self.flags(), [])
        self.assertEqual(self.observe()["attention"], [])

    def test_no_evaluation_stale_and_mismatches(self):
        self.assertEqual(self.flags(), ["no_evaluation"])
        self.evaluate(make_ask(1.0, 1.0))
        later = datetime.now(timezone.utc) + timedelta(days=8)
        self.assertEqual(
            self.observe(now=later)["roles"][0]["profiles"][0]["flags"], ["stale"]
        )
        self.save_profile(generation={"num_ctx": 4096})
        self.assertEqual(self.flags(), ["revision_mismatch"])
        sets = Path(tempfile.mkdtemp())
        (sets / "code.jsonl").write_text(
            "\n".join(json.dumps(r) for r in ROWS[:-1]) + "\n", encoding="utf-8"
        )
        self.evaluate(make_ask(1.0, 1.0))
        obs = self.observe(sets_dir=sets)
        self.assertIn("eval_set_mismatch", obs["roles"][0]["profiles"][0]["flags"])

    def test_min_score_zero_is_never_weak_and_other_roles_not_evaluable(self):
        self.save_profile(
            quality={"min_score": 0}, roles={"assigned": ["code", "general"]}
        )
        self.evaluate(make_ask(0.0, 0.0))
        self.assertEqual(self.flags("code"), [])
        self.assertEqual(self.flags("general"), ["not_evaluable"])

    def test_observe_never_calls_ollama(self):
        with mock.patch.object(
            role_eval, "default_ask", side_effect=AssertionError("rete")
        ):
            with mock.patch.object(httpx, "post", side_effect=AssertionError("rete")):
                self.observe()
                self.propose()


class ProposeTest(Fixture):
    def test_proposals_from_grid_without_duplicates(self):
        created = self.weak_proposals()
        # 3 ctx x 2 think - la combinazione corrente
        self.assertEqual(len(created), 5)
        combos = {
            json.dumps(p["candidate"]["overrides"], sort_keys=True) for p in created
        }
        self.assertEqual(
            combos,
            {
                json.dumps(o, sort_keys=True)
                for o in (
                    {"num_ctx": 4096},
                    {"num_ctx": 12288},
                    {"think": True},
                    {"num_ctx": 4096, "think": True},
                    {"num_ctx": 12288, "think": True},
                )
            },
        )
        for p in created:
            self.assertEqual(team_dev.validate_proposal(p), [])
            self.assertEqual(p["status"], "proposed")
            self.assertEqual(p["baseline"]["revision"], 1)
            self.assertEqual(p["baseline"]["average"], 0.5)
            self.assertEqual(p["cost"]["disk_gb"], 0)
            self.assertTrue(p["risks"])
            self.assertEqual(p["history"][0]["status"], "proposed")
            self.assertFalse(Path(p["baseline"]["reportPath"]).is_absolute())
        again = self.propose()
        self.assertEqual(again["created"], [])
        self.assertEqual(
            {p["id"] for p in again["existing"]}, {p["id"] for p in created}
        )
        self.assertEqual(len(team_dev.list_proposals(self.data)), 5)

    def test_id_depends_on_revision_and_combination(self):
        a = self.weak_proposals()
        self.save_profile(
            generation={"num_ctx": 8192, "num_predict": 512}
        )  # revisione 2
        self.evaluate(make_ask(0.5, 0.5))
        b = self.propose()["created"]
        self.assertTrue({p["id"] for p in a}.isdisjoint({p["id"] for p in b}))
        self.assertEqual(len({p["id"] for p in a + b}), len(a) + len(b))

    def test_no_proposals_for_healthy_or_unevaluated(self):
        self.assertEqual(self.propose()["created"], [])  # no_evaluation
        self.evaluate(make_ask(1.0, 1.0))
        self.assertEqual(self.propose()["created"], [])

    def test_limits_cap_num_ctx_and_disabled_profile_skipped(self):
        self.save_profile(limits={"max_input_tokens": 8192, "vram_max_gb": 6})
        created = self.weak_proposals()
        for p in created:
            self.assertLessEqual(p["candidate"]["overrides"].get("num_ctx", 0), 8192)
            self.assertEqual(p["cost"]["vram_gb_max"], 6)
        # ctx 4096/8192 x think, meno la corrente
        self.assertEqual(len(created), 3)
        self.save_profile(enabled=False)
        self.evaluate(make_ask(0.5, 0.5))
        result = self.propose()
        self.assertEqual(result["created"], [])
        self.assertEqual(result["skipped"][0]["reason"], "profilo disabilitato")


class ExperimentTest(Fixture):
    def test_refused_when_disabled_and_profile_untouched(self):
        proposal = self.weak_proposals()[0]
        before = self.profile_bytes()
        with self.assertRaises(team_dev.TeamDevError) as ctx:
            self.experiment(proposal["id"], make_ask(0.5, 0.9))
        self.assertIn("disattivato", str(ctx.exception))
        self.assertEqual(
            team_dev.get_proposal(proposal["id"], self.data)["status"], "proposed"
        )
        self.assertEqual(self.profile_bytes(), before)

    def test_refused_outside_gpu_window(self):
        proposal = self.weak_proposals()[0]
        self.settings(gpu_window={"start": "22:00", "end": "06:00"})
        with self.assertRaises(team_dev.TeamDevError) as ctx:
            self.experiment(
                proposal["id"], make_ask(0.5, 0.9), local_now=datetime(2026, 9, 30, 12)
            )
        self.assertIn("finestra GPU", str(ctx.exception))
        done = self.experiment(
            proposal["id"], make_ask(0.5, 0.9), local_now=datetime(2026, 9, 30, 23)
        )
        self.assertEqual(done["status"], "experimented")

    def test_better_candidate_is_improved_and_isolated(self):
        before = self.profile_bytes()
        ask = make_ask(0.5, 0.9)
        proposal = self.weak_proposals()[0]
        self.settings()
        done = self.experiment(proposal["id"], ask)
        self.assertEqual(done["status"], "experimented")
        c = done["comparison"]
        self.assertGreater(c["delta"], 0.3)
        self.assertEqual(c["errors"], 0)
        self.assertTrue(c["improved"])
        self.assertAlmostEqual(
            c["candidateAverage"] - c["baselineAverage"], c["delta"], places=4
        )
        self.assertEqual(team_dev.validate_proposal(done), [])
        self.assertEqual(self.profile_bytes(), before)  # nessun effetto sul profilo
        self.assertEqual(len(ask.calls), 2 * len(ROWS))  # stesso set, due volte
        self.assertEqual(ask.calls.count(None), len(ROWS))
        # i report di esperimento non entrano fra quelli ufficiali letti da
        # observe
        self.assertFalse(Path(c["reports"]["baseline"]).is_absolute())
        self.assertEqual(
            role_eval.read_report(
                role_eval.latest_report_path(PID, "code", self.reports)
            )["average"],
            0.5,
        )
        cand = role_eval.read_report(
            self.data / "experiments" / c["reports"]["candidate"]
        )
        self.assertEqual(
            cand["appliedParameters"]["paramOverrides"], done["candidate"]["overrides"]
        )

    def test_worse_candidate_not_improved(self):
        done = self.experimented(base=0.6, cand=0.3)
        self.assertLess(done["comparison"]["delta"], 0)
        self.assertFalse(done["comparison"]["improved"])

    def test_gain_below_threshold_not_improved(self):
        done = self.experimented(base=0.5, cand=0.5)
        self.assertEqual(done["comparison"]["delta"], 0)
        self.assertFalse(done["comparison"]["improved"])

    def test_slower_candidate_beyond_ratio_not_improved(self):
        with mock.patch.object(team_dev, "MIN_BASELINE_SECONDS", 0.01):
            done = self.experimented(base=0.5, cand=0.9)  # veloce: ok
            self.assertTrue(done["comparison"]["improved"])
        proposal = team_dev.list_proposals(self.data)[1]
        with mock.patch.object(team_dev, "MIN_BASELINE_SECONDS", 0.01):
            slow = self.experiment(proposal["id"], make_ask(0.5, 0.9, cand_sleep=0.02))
        self.assertGreater(slow["comparison"]["durationRatio"], 2.0)
        self.assertGreater(slow["comparison"]["delta"], 0.03)
        self.assertFalse(slow["comparison"]["improved"])

    def test_candidate_with_errors_not_improved(self):
        proposal = self.weak_proposals()[0]
        self.settings()
        done = self.experiment(proposal["id"], make_ask(0.5, 1.0, cand_fail=2))
        self.assertEqual(done["status"], "experimented")
        self.assertEqual(done["comparison"]["errors"], 2)
        self.assertFalse(done["comparison"]["improved"])

    def test_only_one_experiment_at_a_time(self):
        first, second = self.weak_proposals()[:2]
        self.settings()
        team_dev.begin_experiment(first["id"], dest_dir=self.dest, data_dir=self.data)
        try:
            with self.assertRaises(team_dev.TeamDevError) as ctx:
                team_dev.begin_experiment(
                    second["id"], dest_dir=self.dest, data_dir=self.data
                )
            self.assertEqual(ctx.exception.kind, "busy")
            self.assertEqual(
                team_dev.get_proposal(second["id"], self.data)["status"], "proposed"
            )
        finally:
            team_dev.execute_experiment(
                first["id"],
                ask=make_ask(0.5, 0.9),
                dest_dir=self.dest,
                data_dir=self.data,
            )
        # lock rilasciato: ora il secondo parte
        done = self.experiment(second["id"], make_ask(0.5, 0.9))
        self.assertEqual(done["status"], "experimented")

    def test_time_limit_fails_and_profile_intact(self):
        proposal = self.weak_proposals()[0]
        self.settings(max_experiment_minutes=1)
        before = self.profile_bytes()
        # ogni lettura dell'orologio avanza di 30 s
        ticks = iter(range(0, 10_000, 30))
        done = self.experiment(
            proposal["id"], make_ask(0.5, 0.9), clock=lambda: next(ticks)
        )
        self.assertEqual(done["status"], "failed")
        self.assertIn("tempo massimo", done["reason"])
        self.assertNotIn("comparison", done)
        self.assertEqual(self.profile_bytes(), before)
        self.assertEqual(self.ledger[-1]["action"], "team_dev.experiment_failed")
        # dopo il fallimento il lock e' libero e si puo' riprovare
        retry = self.experiment(proposal["id"], make_ask(0.5, 0.9))
        self.assertEqual(retry["status"], "experimented")

    def test_ollama_down_fails_cleanly(self):
        proposal = self.weak_proposals()[0]
        self.settings()

        def down(*_a, **_k):
            raise httpx.ConnectError("spento")

        done = self.experiment(proposal["id"], down)
        self.assertEqual(done["status"], "failed")

    def test_base_changed_refuses_experiment(self):
        proposal = self.weak_proposals()[0]
        self.settings()
        self.save_profile(generation={"num_ctx": 4096})
        with self.assertRaises(team_dev.TeamDevError) as ctx:
            self.experiment(proposal["id"], make_ask(0.5, 0.9))
        self.assertIn("base cambiata", str(ctx.exception))


class BlockedOverrideTest(Fixture):
    def test_incomplete_candidate_blocks_combination_until_new_revision(self):
        created = self.weak_proposals()
        self.settings()
        target = next(
            p for p in created if p["candidate"]["overrides"] == {"think": True}
        )
        done = self.experiment(target["id"], make_ask(0.5, 0.9, cand_fail=len(ROWS)))
        self.assertEqual(done["status"], "failed")
        self.assertIn("incomplete", done["reason"])
        blocked = team_dev.load_blocked_overrides(self.data)
        self.assertEqual([b["proposalId"] for b in blocked], [target["id"]])
        raw = json.loads(
            (self.data / team_dev.BLOCKED_FILE).read_text(encoding="utf-8")
        )
        self.assertEqual(raw["schema_version"], "1.0")
        self.assertNotIn(str(self.data), json.dumps(raw))
        # same revision: the combination is skipped, not re-created or listed
        # as existing
        again = self.propose()
        self.assertEqual(again["created"], [])
        self.assertNotIn(target["id"], {p["id"] for p in again["existing"]})
        skipped = [s for s in again["skipped"] if s["reason"] == "blocked_override"]
        self.assertEqual(len(skipped), 1)
        self.assertEqual(skipped[0]["overrides"], {"think": True})
        # a new profile revision unblocks it (new id, proposable again)
        self.save_profile(generation={"num_ctx": 8192, "num_predict": 512})
        self.evaluate(make_ask(0.5, 0.5))
        after = self.propose()
        self.assertFalse(
            [s for s in after["skipped"] if s["reason"] == "blocked_override"]
        )
        self.assertIn(
            {"think": True}, [p["candidate"]["overrides"] for p in after["created"]]
        )

    def test_failing_baseline_does_not_block(self):
        proposal = self.weak_proposals()[0]
        self.settings()

        def down(*_a, **_k):
            raise httpx.ReadTimeout("lento")

        done = self.experiment(proposal["id"], down)
        self.assertEqual(done["status"], "failed")
        self.assertEqual(team_dev.load_blocked_overrides(self.data), [])

    def test_malformed_block_file_is_ignored(self):
        (self.data).mkdir(parents=True, exist_ok=True)
        path = self.data / team_dev.BLOCKED_FILE
        path.write_text("{not json", encoding="utf-8")
        self.assertEqual(team_dev.load_blocked_overrides(self.data), [])
        path.write_text(
            json.dumps({"blocked": [{"proposalId": 1}, "x"]}), encoding="utf-8"
        )
        self.assertEqual(team_dev.load_blocked_overrides(self.data), [])
        self.assertEqual(len(self.weak_proposals()), 5)


class ApplyUndoTest(Fixture):
    def test_apply_needs_strict_owner_approval(self):
        done = self.experimented()
        before = self.profile_bytes()
        for value in (False, None, "true", 1, "yes"):
            with self.assertRaises(team_dev.TeamDevError) as ctx:
                team_dev.apply_proposal(
                    done["id"], value, dest_dir=self.dest, data_dir=self.data
                )
            self.assertEqual(ctx.exception.kind, "forbidden")
        self.assertEqual(self.profile_bytes(), before)
        self.assertEqual(
            team_dev.get_proposal(done["id"], self.data)["status"], "experimented"
        )

    def test_apply_bumps_revision_keeps_quality_and_undo_restores_bytes(self):
        self.save_profile(
            quality={"min_score": 0.8, "status": "stable", "eval_set_id": "x"}
        )
        done = self.experimented()
        before = self.profile_bytes()
        quality = lmp.get_profile(PID, self.dest)["quality"]
        applied = team_dev.apply_proposal(
            done["id"],
            True,
            dest_dir=self.dest,
            data_dir=self.data,
            store=self.store,
            approved_by="owner-1",
        )
        profile = lmp.get_profile(PID, self.dest)
        self.assertEqual(profile["revision"], done["baseline"]["revision"] + 1)
        self.assertEqual(applied["appliedRevision"], profile["revision"])
        self.assertEqual(applied["status"], "applied")
        self.assertEqual(profile["quality"], quality)
        self.assertEqual(profile["quality"]["status"], "stable")
        for name, value in done["candidate"]["overrides"].items():
            self.assertEqual(profile["generation"][name], value)
        self.assertTrue(
            any(e["action"] == "local_model_profile.saved" for e in self.ledger)
        )
        self.assertEqual(applied["history"][-1]["actor"], "owner-1")

        undone = team_dev.undo_proposal(
            done["id"], dest_dir=self.dest, data_dir=self.data, store=self.store
        )
        self.assertEqual(undone["status"], "rolled_back")
        self.assertEqual(self.profile_bytes(), before)  # bit per bit

    def test_keep_alive_goes_to_limits(self):
        self.settings(param_grid={"keep_alive": ["30m"]})
        self.evaluate(make_ask(0.5, 0.5))
        proposal = self.propose()["created"][0]
        done = self.experiment(proposal["id"], make_ask(0.5, 0.9))
        team_dev.apply_proposal(
            done["id"], True, dest_dir=self.dest, data_dir=self.data
        )
        self.assertEqual(lmp.get_profile(PID, self.dest)["limits"]["keep_alive"], "30m")

    def test_apply_refused_when_base_changed(self):
        done = self.experimented()
        # qualcuno modifica il profilo
        self.save_profile(generation={"num_ctx": 2048})
        before = self.profile_bytes()
        with self.assertRaises(team_dev.TeamDevError) as ctx:
            team_dev.apply_proposal(
                done["id"], True, dest_dir=self.dest, data_dir=self.data
            )
        self.assertEqual(ctx.exception.kind, "conflict")
        self.assertIn("base cambiata", str(ctx.exception))
        self.assertEqual(self.profile_bytes(), before)

    def test_apply_refused_unless_experimented_and_improved(self):
        proposal = self.weak_proposals()[0]
        with self.assertRaises(team_dev.TeamDevError):
            team_dev.apply_proposal(
                proposal["id"], True, dest_dir=self.dest, data_dir=self.data
            )
        self.settings()
        done = self.experiment(proposal["id"], make_ask(0.6, 0.3))
        self.assertFalse(done["comparison"]["improved"])
        with self.assertRaises(team_dev.TeamDevError) as ctx:
            team_dev.apply_proposal(
                done["id"], True, dest_dir=self.dest, data_dir=self.data
            )
        self.assertIn("miglioramento", str(ctx.exception))
        self.assertEqual(lmp.get_profile(PID, self.dest)["revision"], 1)

    def test_apply_twice_and_undo_after_later_change(self):
        done = self.experimented()
        team_dev.apply_proposal(
            done["id"], True, dest_dir=self.dest, data_dir=self.data
        )
        with self.assertRaises(team_dev.TeamDevError):
            team_dev.apply_proposal(
                done["id"], True, dest_dir=self.dest, data_dir=self.data
            )
        self.save_profile(limits={"timeout_s": 60})  # modifica successiva
        with self.assertRaises(team_dev.TeamDevError) as ctx:
            team_dev.undo_proposal(done["id"], dest_dir=self.dest, data_dir=self.data)
        self.assertIn("cambiato dopo l'applicazione", str(ctx.exception))

    def test_undo_requires_applied_and_reject(self):
        done = self.experimented()
        with self.assertRaises(team_dev.TeamDevError):
            team_dev.undo_proposal(done["id"], dest_dir=self.dest, data_dir=self.data)
        rejected = team_dev.reject_proposal(
            done["id"], data_dir=self.data, store=self.store
        )
        self.assertEqual(rejected["status"], "rejected")
        with self.assertRaises(team_dev.TeamDevError):
            team_dev.apply_proposal(
                done["id"], True, dest_dir=self.dest, data_dir=self.data
            )
        with self.assertRaises(team_dev.TeamDevError) as ctx:
            team_dev.get_proposal("tp-000000000000", self.data)
        self.assertEqual(ctx.exception.kind, "not_found")
        with self.assertRaises(team_dev.TeamDevError) as ctx:
            team_dev.get_proposal("../settings", self.data)
        self.assertEqual(ctx.exception.kind, "not_found")


class RoleEvalOverridesTest(Fixture):
    def _post(self, captured):
        def post(url, json=None, timeout=None):
            captured.append(json)
            response = mock.Mock()
            response.json.return_value = {"response": "zzz"}
            return response

        return mock.patch.object(role_eval.httpx, "post", side_effect=post)

    def test_overrides_reach_payload_only_for_that_evaluation(self):
        payloads: list[dict] = []
        before = self.profile_bytes()
        with self._post(payloads):
            report = role_eval.run_role_eval(
                PID,
                "code",
                dest_dir=self.dest,
                reports_dir=self.reports,
                write=False,
                param_overrides={"num_ctx": 4096, "think": True, "keep_alive": "1m"},
            )
            base = role_eval.run_role_eval(
                PID, "code", dest_dir=self.dest, reports_dir=self.reports, write=False
            )
        n = len(ROWS)
        first, last = payloads[0], payloads[-1]
        self.assertEqual(first["options"]["num_ctx"], 4096)
        self.assertEqual(
            (first["options"]["temperature"], first["options"]["seed"]), (0, 42)
        )
        self.assertIs(first["think"], True)
        self.assertEqual(first["keep_alive"], "1m")
        self.assertEqual(last["options"]["num_ctx"], 8192)
        self.assertNotEqual(last.get("keep_alive"), "1m")
        self.assertIsNot(last.get("think"), True)
        self.assertEqual(len(payloads), 2 * n)
        applied = report["appliedParameters"]
        self.assertEqual(
            applied["paramOverrides"],
            {"num_ctx": 4096, "think": True, "keep_alive": "1m"},
        )
        self.assertEqual(applied["options"]["num_ctx"], 4096)
        self.assertNotIn("paramOverrides", base["appliedParameters"])
        self.assertEqual(role_eval.validate_report(report), [])
        self.assertEqual(self.profile_bytes(), before)

    def test_unsupported_overrides_rejected(self):
        for bad in ({"temperature": 0.9}, {"seed": 1}, {"nope": 1}):
            with self.assertRaises(role_eval.RoleEvalError, msg=bad):
                role_eval.run_role_eval(
                    PID,
                    "code",
                    ask=make_ask(1, 1),
                    dest_dir=self.dest,
                    write=False,
                    param_overrides=bad,
                )
        with self.assertRaises(role_eval.RoleEvalError):
            role_eval.run_role_eval(
                PID,
                "embedding",
                embedder=lambda _t: [1.0],
                dest_dir=self.dest,
                write=False,
                param_overrides={"num_ctx": 4096},
            )

    def test_ask_without_overrides_keeps_old_signature(self):
        def narrow(model, question, *, base_url):
            return _correct(question)

        report = role_eval.run_role_eval(
            PID, "code", ask=narrow, dest_dir=self.dest, write=False
        )
        self.assertEqual(report["average"], 1.0)


if __name__ == "__main__":
    unittest.main()


class EffectiveParamsTest(Fixture):
    """T-045c: a revision touching only `quality` invalidates nothing."""

    def quality_only_revision(self) -> dict:
        current = lmp.get_profile(PID, self.dest)
        quality = {**current["quality"], "min_score": 0.7}
        return self.save_profile(quality=quality)

    def strip_fingerprint(self, proposal_id: str) -> None:
        path = self.data / "proposals" / f"{proposal_id}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["baseline"]["paramsFingerprint"]
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_fingerprint_ignores_quality_but_not_generation_limits_or_tag(self):
        base = lmp.get_profile(PID, self.dest)
        fp = team_dev.params_fingerprint(base)
        self.assertEqual(
            fp, team_dev.params_fingerprint({**base, "quality": {"min_score": 0.1}})
        )
        self.assertEqual(fp, team_dev.params_fingerprint({**base, "enabled": False}))
        self.assertNotEqual(
            fp, team_dev.params_fingerprint({**base, "generation": {"num_ctx": 1}})
        )
        self.assertNotEqual(
            fp, team_dev.params_fingerprint({**base, "limits": {"timeout_s": 5}})
        )
        self.assertNotEqual(
            fp, team_dev.params_fingerprint({**base, "ollama_tag": "other:1b"})
        )

    def test_effective_params_unchanged_by_revision_and_snapshot(self):
        self.quality_only_revision()  # revision 2
        current = lmp.get_profile(PID, self.dest)
        self.assertTrue(team_dev.effective_params_unchanged(current, 1, self.dest))
        self.assertTrue(
            team_dev.effective_params_unchanged(
                current, lmp.get_profile_revision(PID, 1, self.dest)
            )
        )
        self.assertFalse(team_dev.effective_params_unchanged(current, 99, self.dest))
        self.assertFalse(team_dev.effective_params_unchanged(current, None))

    def test_quality_only_revision_gives_no_revision_mismatch(self):
        self.evaluate(make_ask(1.0, 1.0))
        saved = self.quality_only_revision()
        self.assertEqual(saved["revision"], 2)
        self.assertEqual(self.flags(), [])
        entry = self.observe()["roles"][0]["profiles"][0]
        self.assertEqual(entry["revision"], 2)
        self.assertEqual(entry["latest"]["profileRevision"], 1)

    def test_promote_to_stable_gives_no_revision_mismatch(self):
        report = self.evaluate(make_ask(1.0, 1.0))
        path = next(self.reports.rglob("*.json"))
        role_eval.promote_to_stable(PID, "code", path, True, dest_dir=self.dest)
        self.assertGreater(lmp.get_profile(PID, self.dest)["revision"], 1)
        self.assertEqual(report["profileRevision"], 1)
        self.assertEqual(self.flags(), [])

    def test_real_param_change_gives_revision_mismatch(self):
        self.evaluate(make_ask(1.0, 1.0))
        self.save_profile(generation={"num_ctx": 4096})
        self.assertEqual(self.flags(), ["revision_mismatch"])

    def test_report_of_unknown_revision_is_mismatch(self):
        self.evaluate(make_ask(1.0, 1.0))
        self.quality_only_revision()
        (self.dest / PID / "history" / "000001.json").unlink()
        self.assertEqual(self.flags(), ["revision_mismatch"])

    def test_proposals_idempotent_across_quality_only_revision(self):
        first = self.weak_proposals()
        self.quality_only_revision()
        self.evaluate(make_ask(0.5, 0.5))
        again = self.propose()
        self.assertEqual(again["created"], [])
        self.assertEqual({p["id"] for p in again["existing"]}, {p["id"] for p in first})
        self.assertEqual(len(team_dev.list_proposals(self.data)), len(first))

    def test_blocked_survives_quality_only_revision_and_real_change_unblocks(self):
        created = self.weak_proposals()
        self.settings()
        target = next(
            p for p in created if p["candidate"]["overrides"] == {"think": True}
        )
        self.experiment(target["id"], make_ask(0.5, 0.9, cand_fail=len(ROWS)))
        self.quality_only_revision()
        self.evaluate(make_ask(0.5, 0.5))
        skipped = [
            s for s in self.propose()["skipped"] if s["reason"] == "blocked_override"
        ]
        self.assertEqual(len(skipped), 1)
        self.save_profile(generation={"num_ctx": 4096})
        self.evaluate(make_ask(0.5, 0.5))
        after = self.propose()
        self.assertFalse(
            [s for s in after["skipped"] if s["reason"] == "blocked_override"]
        )
        self.assertIn(
            {"think": True}, [p["candidate"]["overrides"] for p in after["created"]]
        )

    def test_experiment_and_apply_accepted_after_quality_only_revision(self):
        proposal = self.weak_proposals()[0]
        self.assertTrue(proposal["baseline"]["paramsFingerprint"])
        self.settings()
        self.quality_only_revision()
        done = self.experiment(proposal["id"], make_ask(0.5, 0.9))
        self.assertEqual(done["status"], "experimented")
        self.quality_only_revision()
        applied = team_dev.apply_proposal(
            done["id"], True, dest_dir=self.dest, data_dir=self.data
        )
        self.assertEqual(applied["status"], "applied")

    def test_experiment_and_apply_refused_after_real_change(self):
        proposal = self.weak_proposals()[0]
        self.settings()
        self.save_profile(generation={"num_ctx": 4096})
        with self.assertRaises(team_dev.TeamDevError) as ctx:
            self.experiment(proposal["id"], make_ask(0.5, 0.9))
        self.assertIn("base cambiata", str(ctx.exception))

    def test_apply_refused_after_real_change(self):
        done = self.experimented()
        self.save_profile(limits={"timeout_s": 60})
        with self.assertRaises(team_dev.TeamDevError) as ctx:
            team_dev.apply_proposal(
                done["id"], True, dest_dir=self.dest, data_dir=self.data
            )
        self.assertIn("base cambiata", str(ctx.exception))

    def test_old_proposals_without_fingerprint_fall_back_to_revision(self):
        proposal = self.weak_proposals()[0]
        self.strip_fingerprint(proposal["id"])
        self.settings()
        done = self.experiment(
            proposal["id"], make_ask(0.5, 0.9)
        )  # same revision: accepted
        self.assertEqual(done["status"], "experimented")
        self.quality_only_revision()  # old format: revision differs -> conservative refusal
        with self.assertRaises(team_dev.TeamDevError) as ctx:
            team_dev.apply_proposal(
                done["id"], True, dest_dir=self.dest, data_dir=self.data
            )
        self.assertIn("base cambiata", str(ctx.exception))

    def test_undo_refused_after_quality_only_change(self):
        done = self.experimented()
        team_dev.apply_proposal(
            done["id"], True, dest_dir=self.dest, data_dir=self.data
        )
        self.quality_only_revision()
        with self.assertRaises(team_dev.TeamDevError) as ctx:
            team_dev.undo_proposal(done["id"], dest_dir=self.dest, data_dir=self.data)
        self.assertIn("cambiato dopo l'applicazione", str(ctx.exception))

    def test_proposal_with_fingerprint_matches_schema(self):
        import jsonschema

        schema = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "schemas/contracts/team-proposal.schema.json"
            ).read_text(encoding="utf-8")
        )
        proposal = self.weak_proposals()[0]
        jsonschema.validate(proposal, schema)
        self.strip_fingerprint(proposal["id"])
        jsonschema.validate(team_dev.get_proposal(proposal["id"], self.data), schema)
