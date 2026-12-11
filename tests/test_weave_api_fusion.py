"""Gate di fusione dietro le API di Weave (SPEC 005 §3, §9; S10b).

Contratto (decisione di Carlo, 11/12/2026): VERIFIED da solo non unisce mai, serve sempre
l'ok umano dal Gate. Vale per lo stato VERIFIED del Live Workspace e per il verdetto
VERIFIED_BY_GATES della fusione.
"""

from __future__ import annotations

import dataclasses

from ryzhuk_os import weave_fusion_gates as gates
from ryzhuk_os.weave_api_fusion import FusionDesk, spec_text, writes_report
from ryzhuk_os.weave_fusion_intent import FrozenSpec, VerdictState
from ryzhuk_os.weave_live_fs import LiveError
from ryzhuk_os.weave_live_verify import GateCommand
from tests.test_weave_api import ApiCase
from tests.test_weave_fusion_intent import BASE, PATH, SPEC, A, B, booking, runner
from tests.weave_live_support import agent


def junit_check(name, kind="behaviour", argv=None):
    return gates.Check(name, kind, GateCommand(name, argv or (name, "--junitxml={junit}")))


CHECKS = (
    junit_check("test_empty_name"),
    junit_check("test_audit"),
    junit_check("test_valid_booking"),
    junit_check("test_no_side_effect_on_error"),
    junit_check("regressione", "regression"),
)


def test_report_env_counts_only_inside_a_shell():
    env_arg = '--junitxml="$WEAVE_JUNIT_XML"'
    assert not writes_report(
        junit_check("r", argv=("pytest", env_arg))
    )  # senza shell non si espande
    assert writes_report(junit_check("r", argv=("sh", "-c", "pytest " + env_arg)))
    assert writes_report(
        junit_check("r", argv=(r"C:\Windows\cmd.exe", "/c", "x %WEAVE_JUNIT_XML%"))
    )
    assert writes_report(junit_check("r", argv=("pytest", "--junitxml={junit}")))
    assert not writes_report(gates.Check("r", "behaviour", GateCommand("r", ())))


class FusionCase(ApiCase):
    def setUp(self):
        super().setUp()
        self.head_p = self.head  # testa di «p», usata da `propose`
        self.fhead = self.project({PATH: BASE}, name="f")
        self.reviewer = agent("revisore", extra=("comandi",))
        self.calls = []

        def spy(argv, cwd, env, timeout):
            self.calls.append(argv)
            return runner(argv, cwd, env, timeout)

        self.desk = FusionDesk(self.ws, CHECKS, runner=spy)
        self.snapshot, self.composition = booking()
        self.assertEqual(self.desk.snapshot("f"), self.snapshot)
        # SPEC e proposte registrate nel Workspace: la fonte vera di autori e requisiti
        self.ws.set_spec(self.a, "f", SPEC.spec_id, spec_text(SPEC))
        for name, data in (("claude", A), ("gpt", B)):
            self.ws.propose(
                agent(name), "f", task_id="T-" + name, base_revision=self.fhead,
                intent=f"lato {name}", writes={PATH: data}, idempotency_key="src-" + name,
                spec_id=SPEC.spec_id,
            )  # fmt: skip

    def held(self, who, composition, spec=SPEC):
        verdict = self.desk.verify(who, "f", composition, spec, review="APPROVE")
        self.assertIs(verdict.state, VerdictState.HOLD)
        self.assertEqual(self.calls, [])  # nessun controllo eseguito
        return verdict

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

    def test_an_author_or_the_mediator_cannot_verify(self):
        for name in ("claude", "gpt", "mediatore"):
            with self.assertRaises(LiveError) as caught:
                self.desk.verify(
                    agent(name, extra=("comandi",)), "f", self.composition, SPEC, review="APPROVE"
                )
            self.assertEqual(caught.exception.code, "POLICY_DENIED")
        self.assertEqual(self.calls, [])  # nessun controllo sul codice dell'autore
        self.assertEqual(self.desk.verdicts(), {})

    def test_authors_and_spec_come_from_the_workspace(self):
        claims = self.composition.intents
        # l'autore vero si nasconde dietro un nome finto per farsi revisore
        fake = dataclasses.replace(claims[0], author="revisore-2")
        masked = dataclasses.replace(
            self.composition, intents=(fake, claims[1]), authors=("revisore-2", "gpt")
        )
        with self.assertRaises(LiveError) as caught:  # ha una proposta aperta sul file
            self.desk.verify(agent("claude", extra=("comandi",)), "f", masked, SPEC)
        self.assertEqual(caught.exception.code, "POLICY_DENIED")
        verdict = self.held(self.reviewer, masked)  # l'intento finto non e' registrato
        self.assertIn("registrat", verdict.reason)
        # SPEC con meno requisiti di quella registrata
        reduced = FrozenSpec(SPEC.spec_id, SPEC.requirements[:1])
        _, smaller = booking(spec=reduced)
        verdict = self.held(self.reviewer, smaller, reduced)
        self.assertIn("SPEC", verdict.reason)
        # proposta registrata con un contenuto diverso da quello dichiarato
        _, other = booking(a=B + b"\n# altro\n")
        self.held(self.reviewer, other)

    def test_an_owner_of_a_touched_proposal_cannot_verify_by_omitting_its_intent(self):
        claude, gpt = self.composition.intents
        self.assertEqual((claude.author, gpt.author), ("claude", "gpt"))
        # claude omette il proprio intento e mette un mediatore finto: resta parte in causa
        only_gpt = dataclasses.replace(
            self.composition, intents=(gpt,), authors=("gpt",), mediator="mediatore-finto"
        )
        with self.assertRaises(LiveError) as caught:
            self.desk.verify(
                agent("claude", extra=("comandi",)), "f", only_gpt, SPEC, review="APPROVE"
            )
        self.assertEqual(caught.exception.code, "POLICY_DENIED")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.desk.verdicts(), {})
        # una proposta ritirata non rende parte in causa: il revisore terzo resta ammesso
        withdrawn = self.ws.propose(
            self.reviewer, "f", task_id="T-rev", base_revision=self.fhead, intent="bozza",
            writes={PATH: A + b"\n# bozza\n"}, idempotency_key="src-rev", spec_id=SPEC.spec_id,
        )  # fmt: skip
        self.ws.cancel(self.reviewer, withdrawn["transaction_id"])
        self.verified()

    def test_nothing_registered_holds(self):
        g = self.project({PATH: BASE}, name="g")
        self.assertTrue(g)
        verdict = self.desk.verify(self.reviewer, "g", self.composition, SPEC, review="APPROVE")
        self.assertIs(verdict.state, VerdictState.HOLD)
        self.assertEqual(self.calls, [])

    def test_spec_change_makes_the_fusion_stale(self):
        verdict = self.verified()
        self.ws.set_spec(self.a, "f", SPEC.spec_id, spec_text(SPEC) + " ")
        with self.assertRaises(LiveError) as caught:  # prima della coda
            self.desk.submit(self.reviewer, verdict.candidate_revision)
        self.assertEqual(caught.exception.code, "SPEC_STALE")
        self.ws.set_spec(self.a, "f", SPEC.spec_id, spec_text(SPEC))
        tid = self.desk.submit(self.reviewer, verdict.candidate_revision)["transaction_id"]
        self.ws.reconcile(self.reviewer, tid)
        self.ws.verify(self.checker, tid)
        self.ws.set_spec(self.a, "f", SPEC.spec_id, "cambiata")  # dopo la coda
        self.assertEqual(self.ws.proposal(tid)["code"], "SPEC_STALE")
        with self.assertRaises(LiveError):
            self.ws.promote(self.reviewer, tid)
        self.assertEqual(self.ws.head("f"), self.fhead)

    def test_propose_rechecks_the_expected_spec_in_its_transaction(self):
        for expected in (SPEC.digest + "x", "sha256:altra"):
            with self.assertRaises(LiveError) as caught:
                self.ws.propose(
                    self.reviewer, "f", task_id="T-x", base_revision=self.fhead, intent="x",
                    writes={PATH: A}, idempotency_key="k-" + expected, spec_id=SPEC.spec_id,
                    expected_spec_hash=expected,
                )  # fmt: skip
            self.assertEqual(caught.exception.code, "SPEC_STALE")
        self.assertEqual(len(self.ws.proposals("f")), 2)  # nessuna proposta in piu'
        landed = self.ws.propose(
            self.reviewer, "f", task_id="T-x", base_revision=self.fhead, intent="x",
            writes={PATH: A}, idempotency_key="k-ok", spec_id=SPEC.spec_id,
            expected_spec_hash=SPEC.digest,
        )  # fmt: skip
        self.assertEqual(landed["state"], "PROPOSED")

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

    def test_non_numeric_ttl_is_a_bad_request(self):
        body = {
            "project_id": "p",
            "resource": "m.py",
            "mode": "EDIT_EXCLUSIVE",
            "task_id": "T",
            "ttl": "x",
        }
        self.assertEqual(self.err("POST", "/v1/weave/claims", body=body)["code"], "INVALID_REQUEST")
        for ttl in (True, [1], "nan", "inf"):
            body["ttl"] = ttl
            self.assertEqual(
                self.err("POST", "/v1/weave/claims", body=body)["code"], "INVALID_REQUEST"
            )
        body["ttl"] = "120"
        claim = self.ok("POST", "/v1/weave/claims", body=body)
        token = {"fencing_token": claim["fencing_token"], "ttl": "lungo"}
        path = f"/v1/weave/claims/{claim['claim_id']}/heartbeat"
        self.assertEqual(self.err("POST", path, body=token)["code"], "INVALID_REQUEST")


class FakeGate:
    def __init__(self):
        self.store = self
        self.asked = []

    def ask(self, who, capability, detail):
        self.asked.append(detail)
        return True

    def note_action(self, *args):
        pass


def test_approval_detail_shows_proposer_and_candidate():
    from ryzhuk_os.weave_api import gate_approval

    gate = FakeGate()
    check = gate_approval(gate, owners=("capo",))
    subject = {"transaction_id": "tx-1", "agent_id": "claude", "candidate_hash": "sha256:abc"}
    assert check({**subject, "intent": "fusione"}, "capo") is True
    assert "claude" in gate.asked[0] and "sha256:abc" in gate.asked[0]
    assert check({}, "capo") is True  # valori vuoti: nessun errore
