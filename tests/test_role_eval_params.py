"""T-043c: la valutazione per ruolo usa i parametri del profilo (nessuna rete reale:
`httpx.post` e' sostituito da un server finto)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ryzhuk_os import local_model_profile as lmp  # noqa: E402
from ryzhuk_os import role_eval  # noqa: E402

PID = "qwen2-5-coder-7b"
TAG = "qwen2.5-coder:7b"


class _Resp:
    def __init__(self, data: dict):
        self._data = data

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return self._data


class ParamsCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.profiles = self.tmp / "profiles"

    def _save(self, generation=None, limits=None) -> None:
        lmp.save_profile(
            {
                "id": PID,
                "ollama_tag": TAG,
                "enabled": True,
                "roles": {"assigned": ["code", "router", "embedding"]},
                "generation": generation or {},
                "limits": limits or {},
                "quality": {"min_score": 0.5},
            },
            dest_dir=self.profiles,
        )

    def _run(self, post, role="code", **kwargs) -> dict:
        with mock.patch.object(httpx, "post", post):
            return role_eval.run_role_eval(
                PID,
                role,
                dest_dir=self.profiles,
                reports_dir=self.tmp / "reports",
                **kwargs,
            )

    def test_payload_carries_profile_parameters(self):
        self._save(
            {"num_ctx": 6144, "think": False}, {"keep_alive": "10m", "timeout_s": 77}
        )
        calls: list[dict] = []

        def post(url, *, json, timeout):
            calls.append({"url": url, "json": json, "timeout": timeout})
            return _Resp({"response": "ok"})

        report = self._run(post)
        first = calls[0]["json"]
        self.assertTrue(calls[0]["url"].endswith("/api/generate"))
        self.assertEqual(first["model"], TAG)
        self.assertIs(first["stream"], False)
        self.assertEqual(first["options"]["num_ctx"], 6144)
        self.assertEqual(first["options"]["temperature"], 0)
        self.assertEqual(first["options"]["seed"], role_eval.EVAL_SEED)
        self.assertIs(first["think"], False)
        self.assertEqual(first["keep_alive"], "10m")
        self.assertNotIn("format", first)
        self.assertEqual(calls[0]["timeout"], 77)
        applied = report["appliedParameters"]
        self.assertEqual(applied["options"], first["options"])
        self.assertEqual(applied["per_question_timeout_s"], 77)
        self.assertEqual(role_eval.validate_report(report), [])
        # il profilo non e' stato toccato
        self.assertNotEqual(
            lmp.get_profile(PID, self.profiles)["generation"].get("temperature"), 0
        )

    def test_profile_without_think_omits_it(self):
        self._save({"num_ctx": 4096})
        with mock.patch.object(
            lmp, "ollama_payload_fields", return_value={"options": {"num_ctx": 4096}}
        ):
            fields = role_eval.eval_fields(TAG, self.profiles)
        self.assertNotIn("think", fields)
        self.assertEqual(
            fields["options"], {"num_ctx": 4096, "temperature": 0, "seed": 42}
        )

    def test_timeout_parameter_and_default(self):
        self._save()
        self.assertEqual(role_eval.question_timeout({"limits": {}}), 300.0)
        self.assertEqual(
            role_eval.question_timeout({"limits": {"timeout_s": 90}}), 90.0
        )
        self.assertEqual(
            role_eval.question_timeout({"limits": {"timeout_s": 90}}, 12), 12.0
        )

    def test_one_timeout_is_recorded_not_fatal(self):
        self._save()
        rows = role_eval.load_set("code")
        state = {"n": 0}

        def post(url, *, json, timeout):
            state["n"] += 1
            if state["n"] == 1:
                raise httpx.ReadTimeout("lento")
            return _Resp({"response": "x"})

        report = self._run(post)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["errors"], 1)
        self.assertEqual(report["details"][0]["error"], "ReadTimeout")
        self.assertEqual(report["details"][0]["score"], 0)
        self.assertEqual(len(report["details"]), len(rows))
        self.assertEqual(role_eval.validate_report(report), [])

    def test_over_30_percent_errors_is_incomplete_and_not_promotable(self):
        self._save()
        rows = role_eval.load_set("code")
        limit = int(len(rows) * 0.3) + 1  # primo numero di errori > 30%
        state = {"n": 0}

        def post(url, *, json, timeout):
            state["n"] += 1
            if state["n"] <= limit:
                raise httpx.ReadTimeout("lento")
            return _Resp({"response": "x"})

        report = self._run(post)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["errors"], limit)
        self.assertEqual(role_eval.validate_report(report), [])
        with self.assertRaises(role_eval.PromotionError):
            role_eval.promote_to_stable(
                PID,
                "code",
                report["reportPath"],
                True,
                dest_dir=self.profiles,
                store=mock.Mock(),
            )
        self.assertNotEqual(
            (lmp.get_profile(PID, self.profiles).get("quality") or {}).get("status"),
            "stable",
        )

    def test_ollama_down_still_raises(self):
        self._save()

        def post(url, *, json, timeout):
            raise httpx.ConnectError("spento")

        with self.assertRaises(httpx.ConnectError):
            self._run(post)

    def test_empty_response_with_thinking(self):
        self._save()

        def post(url, *, json, timeout):
            return _Resp({"response": "", "thinking": "sto pensando"})

        report = self._run(post)
        self.assertEqual(report["errors"], 0)
        self.assertTrue(
            all(d["emptyResponse"] and d["score"] == 0 for d in report["details"])
        )

    def test_thinking_is_not_scored(self):
        self._save()
        by_q = {r["question"]: r for r in role_eval.load_set("code")}

        def post(url, *, json, timeout):
            row = by_q[json["prompt"]]
            good = " ".join(g.split("|")[0] for g in row["must_include_any_of_each"])
            return _Resp({"response": "boh", "thinking": good})

        report = self._run(post)
        self.assertEqual(report["average"], 0.0)

    def test_embedding_applied_parameters_only_model(self):
        self._save()
        report = self._run(
            mock.Mock(), role="embedding", embedder=lambda text: [1.0, 0.0]
        )
        self.assertEqual(report["appliedParameters"], {"model": TAG})


if __name__ == "__main__":
    unittest.main()
