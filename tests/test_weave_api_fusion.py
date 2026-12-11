"""Gate di fusione dietro le API di Weave (SPEC 005 §3, §9; S10b).

Contratto (decisione di Carlo, 11/12/2026): VERIFIED da solo non unisce mai, serve sempre
l'ok umano dal Gate. Vale per lo stato VERIFIED del Live Workspace e per il verdetto
VERIFIED_BY_GATES della fusione.
"""

from __future__ import annotations

from ryzhuk_os import weave_fusion_gates as gates
from ryzhuk_os.weave_api_fusion import FusionDesk
from ryzhuk_os.weave_fusion_intent import VerdictState
from ryzhuk_os.weave_live_fs import LiveError
from ryzhuk_os.weave_live_verify import GateCommand
from tests.test_weave_api import ApiCase
from tests.test_weave_fusion_intent import BASE, PATH, SPEC, booking, runner
from tests.weave_live_support import agent


def junit_check(name, kind="behaviour", argv=None):
    return gates.Check(name, kind, GateCommand(name, argv or (name, "--junitxml={junit}")))


CHECKS = (
    junit_check("test_empty_name"),
    junit_check("test_audit"),
    junit_check("test_valid_booking"),
    junit_check("test_no_side_effect_on_error"),
    junit_check("regressione", "regression", ("regressione", '--junitxml="$WEAVE_JUNIT_XML"')),
)


class FusionCase(ApiCase):
    def setUp(self):
        super().setUp()
        self.head_p = self.head  # testa di «p», usata da `propose`
        self.fhead = self.project({PATH: BASE}, name="f")
        self.reviewer = agent("revisore", extra=("comandi",))
        self.desk = FusionDesk(self.ws, CHECKS, runner=runner)
        self.snapshot, self.composition = booking()
        self.assertEqual(self.desk.snapshot("f"), self.snapshot)

    def verified(self):
        verdict = self.desk.verify(self.reviewer, "f", self.composition, SPEC, review="APPROVE")
        self.assertIs(verdict.state, VerdictState.VERIFIED_BY_GATES, verdict.reason)
        return verdict


class TestVerifiedNeverLandsAlone(FusionCase):
    """VERIFIED da solo non unisce mai: serve sempre l'ok umano dal Gate."""

    def test_live_verified_without_approval_does_not_promote(self):
        tid = self.propose()["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.assertEqual(self.ws.verify(self.checker, tid)["state"], "VERIFIED")
        with self.assertRaises(LiveError) as caught:
            self.ws.promote(self.a, tid)
        self.assertEqual(caught.exception.code, "APPROVAL_REQUIRED")
        self.assertEqual(self.ws.head("p"), self.head_p)

    def test_live_silence_or_no_from_the_person_does_not_promote(self):
        tid = self.propose()["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.ws.verify(self.checker, tid)
        self.answers.append(False)  # la persona dice no; poi il silenzio
        for _ in range(2):
            with self.assertRaises(LiveError):
                self.ws.approve(self.boss, tid, "capo")
        with self.assertRaises(LiveError):
            self.ws.promote(self.a, tid)
        self.assertEqual(self.ws.head("p"), self.head_p)

    def test_fusion_verified_by_gates_only_enters_the_queue(self):
        verdict = self.verified()
        landed = self.desk.submit(self.reviewer, verdict.candidate_revision)
        self.assertEqual(self.ws.head("f"), self.fhead)  # nessuna unione
        tid = landed["transaction_id"]
        self.ws.reconcile(self.reviewer, tid)
        self.ws.verify(self.checker, tid)
        with self.assertRaises(LiveError) as caught:
            self.ws.promote(self.reviewer, tid)
        self.assertEqual(caught.exception.code, "APPROVAL_REQUIRED")
        self.assertEqual(self.ws.head("f"), self.fhead)
        self.answers.append(True)  # solo l'ok della persona dal Gate apre la promozione
        self.ws.approve(self.boss, tid, "capo")
        self.ws.promote(self.reviewer, tid)
        self.assertNotEqual(self.ws.head("f"), self.fhead)
        self.assertEqual(self.ws.read_file("f", PATH), self.composition.candidate[PATH])


class TestFusionDesk(FusionCase):
    def test_reviewer_is_the_caller_and_is_always_required(self):
        verdict = self.desk.verify(self.reviewer, "f", self.composition, SPEC)
        self.assertIs(verdict.state, VerdictState.HOLD)
        self.assertIn("revisore", verdict.reason)
        author = agent("claude", extra=("comandi",))  # un autore non si fa da revisore
        verdict = self.desk.verify(author, "f", self.composition, SPEC, review="APPROVE")
        self.assertIs(verdict.state, VerdictState.HOLD)

    def test_a_check_without_junit_report_holds_without_running(self):
        calls = []

        def spy(argv, cwd, env, timeout):
            calls.append(argv)
            return runner(argv, cwd, env, timeout)

        bare = (*CHECKS[:-1], junit_check("regressione", "regression", ("pytest", "-q")))
        desk = FusionDesk(self.ws, bare, runner=spy)
        verdict = desk.verify(self.reviewer, "f", self.composition, SPEC, review="APPROVE")
        self.assertIs(verdict.state, VerdictState.HOLD)
        self.assertIn("junit", verdict.reason)
        self.assertEqual(calls, [])

    def test_permissions_are_checked(self):
        no_commands = agent("revisore")
        with self.assertRaises(LiveError) as caught:
            self.desk.verify(no_commands, "f", self.composition, SPEC, review="APPROVE")
        self.assertEqual(caught.exception.code, "POLICY_DENIED")
        verdict = self.verified()
        with self.assertRaises(LiveError):
            self.desk.submit(agent("x", allowed=False), verdict.candidate_revision)

    def test_hold_or_unknown_or_stale_cannot_be_submitted(self):
        self.desk.verify(self.reviewer, "f", self.composition, SPEC)  # HOLD
        for rev in (self.composition.candidate_revision, "", "sconosciuta"):
            with self.assertRaises(LiveError):
                self.desk.submit(self.reviewer, rev)
        verdict = self.verified()
        tid = self.propose(who=self.a)["transaction_id"]  # muove la testa di «p», non di «f»
        self.assertTrue(tid)
        moved = self.ws.propose(
            self.a, "f", task_id="T", base_revision=self.fhead, intent="altro",
            writes={"NOTE.md": b"# altro\n"}, idempotency_key="m",
        )  # fmt: skip
        self.answers.append(True)
        self.land(self.a, moved["transaction_id"])
        with self.assertRaises(LiveError) as caught:
            self.desk.submit(self.reviewer, verdict.candidate_revision)
        self.assertEqual(caught.exception.code, "HEAD_MOVED")

    def test_empty_values_do_not_break(self):
        empty = FusionDesk(self.ws, ())
        verdict = empty.verify(self.reviewer, "f", self.composition, SPEC, review="")
        self.assertIs(verdict.state, VerdictState.HOLD)
        with self.assertRaises(LiveError):
            empty.verify({}, "f", self.composition, SPEC)


class TestFusionRoute(FusionCase):
    def test_submit_route_and_unconfigured_api(self):
        from ryzhuk_os.weave_api import WeaveApi

        verdict = self.verified()
        rev = verdict.candidate_revision
        api = WeaveApi(self.ws, fusion=self.desk)
        out = api.handle("POST", f"/v1/weave/fusions/{rev}/submit", self.reviewer)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["data"]["state"], "PROPOSED")
        bare = WeaveApi(self.ws).handle("POST", f"/v1/weave/fusions/{rev}/submit", self.reviewer)
        self.assertEqual(bare["error"]["code"], "NOT_FOUND")
