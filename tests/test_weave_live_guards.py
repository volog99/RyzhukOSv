"""Live Workspace: protezioni chieste dalla revisione indipendente della PR #27 (S08)."""

from pathlib import Path

from tests.test_weave_live import code_of
from tests.weave_live_support import GATES, SRC, LiveCase, agent


class TestViewIsConfined(LiveCase):
    def test_view_goes_only_into_the_views_folder(self):
        self.project()
        outside = self.base / "fuori"
        self.assertEqual(code_of(self.ws.view, self.b, "p", outside), "INVALID_PATH")
        self.assertEqual(code_of(self.ws.view, self.b, "p", "../fuori"), "INVALID_PATH")
        self.assertEqual(code_of(self.ws.view, self.b, "p", ""), "INVALID_PATH")
        self.assertFalse(outside.exists())
        inside = self.ws.view(self.b, "p", self.ws.views_dir / "uno")
        self.assertTrue(Path(inside["path"]).is_relative_to(self.ws.views_dir.resolve()))

    def test_view_refuses_a_folder_that_is_not_empty(self):
        self.project()
        self.ws.view(self.b, "p", "due")
        self.assertEqual(code_of(self.ws.view, self.b, "p", "due"), "POLICY_DENIED")

    def test_view_only_of_head_or_past_heads_of_the_project(self):
        head = self.project()
        self.project({"q.txt": b"q"}, name="q")
        other = self.ws.head("q")
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k")["transaction_id"]
        candidate = self.ws.reconcile(self.a, tid)["candidate_hash"]
        self.assertEqual(
            code_of(self.ws.view, self.b, "p", "c", revision=candidate), "POLICY_DENIED"
        )
        self.assertEqual(code_of(self.ws.view, self.b, "p", "o", revision=other), "POLICY_DENIED")
        self.ws.verify(self.checker, tid)
        self.ws.approve(self.boss, tid, "capo")
        self.ws.promote(self.a, tid)
        self.assertEqual(self.ws.view(self.b, "p", "vecchia", revision=head)["revision"], head)
        self.assertEqual(self.ws.view(self.b, "p", "nuova")["revision"], candidate)


class TestVerifyNeedsCommands(LiveCase):
    def test_the_proposer_never_starts_the_checks(self):
        head = self.project()
        proposer = agent("a", extra=("comandi",))
        tid = self.propose(proposer, head, {"n.txt": b"1"}, "k", tests=["ok"])["transaction_id"]
        self.ws.reconcile(proposer, tid)
        self.assertEqual(code_of(self.ws.verify, proposer, tid), "POLICY_DENIED")
        self.assertEqual(self.ws.proposal(tid)["state"], "RECONCILED")

    def test_verify_passes_through_the_commands_permission(self):
        head = self.project()
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k", tests=["ok"])["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.assertEqual(code_of(self.ws.verify, self.b, tid), "POLICY_DENIED")
        self.assertEqual(self.ws.receipts(tid), [])
        self.assertEqual(self.ws.verify(self.checker, tid)["state"], "VERIFIED")
        outcomes = [r["outcome"] for r in self.store.audit(kind="comandi")]
        self.assertEqual(sorted(outcomes), ["fatto", "rifiutato"])


class TestImportIsConfined(LiveCase):
    def test_import_only_below_the_projects_root(self):
        outside = self.base / "altrove"
        outside.mkdir()
        (outside / "a.txt").write_bytes(b"a")
        self.assertEqual(
            code_of(self.ws.import_directory, self.boss, "z", outside), "POLICY_DENIED"
        )
        sneaky = self.sources / ".." / "altrove"
        self.assertEqual(code_of(self.ws.import_directory, self.boss, "z", sneaky), "POLICY_DENIED")
        self.assertEqual(code_of(self.ws.import_directory, self.boss, "z", ""), "POLICY_DENIED")
        self.assertEqual(code_of(self.ws.head, "z"), "STALE_BASE")

    def test_without_a_projects_root_nothing_is_imported(self):
        self.ws.close()
        self.ws = self.open(projects_root=None)
        (self.sources / "x").mkdir()
        self.assertEqual(
            code_of(self.ws.import_directory, self.boss, "z", self.sources / "x"), "POLICY_DENIED"
        )

    def test_the_state_folder_is_never_imported(self):
        self.ws.close()
        self.ws = self.open(projects_root=self.base)
        state = self.base / "state"
        self.assertEqual(code_of(self.ws.import_directory, self.boss, "z", state), "POLICY_DENIED")
        self.assertEqual(
            code_of(self.ws.import_directory, self.boss, "z", self.base), "POLICY_DENIED"
        )


class TestCancelAndReassign(LiveCase):
    def test_only_the_proposer_cancels(self):
        head = self.project()
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k")["transaction_id"]
        self.assertEqual(code_of(self.ws.cancel, self.b, tid), "POLICY_DENIED")
        self.assertEqual(self.ws.proposal(tid)["state"], "PROPOSED")
        self.assertEqual(self.ws.cancel(self.a, tid)["state"], "CANCELLED")

    def test_reassign_needs_an_approval(self):
        self.project()
        old = self.ws.claim(self.a, "p", "m.py", "EDIT_EXCLUSIVE", "T")
        director = agent("regia")
        for by in ("", "intruso", "b", "regia"):
            with self.subTest(by=by):
                self.assertEqual(
                    code_of(self.ws.reassign, director, old["claim_id"], "b", approved_by=by),
                    "APPROVAL_REQUIRED",
                )
        self.assertEqual(
            self.ws.heartbeat(self.a, old["claim_id"], old["fencing_token"])["state"], "active"
        )
        new = self.ws.reassign(director, old["claim_id"], "b", approved_by="capo")
        self.assertEqual(new["owner"], "b")


class TestStateTransitions(LiveCase):
    def _verified(self, head, key="k", **kw):
        tid = self.propose(self.a, head, {f"{key}.txt": b"1"}, key, **kw)["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.ws.verify(self.checker, tid)
        return tid

    def test_a_failed_promotion_does_not_undo_other_states(self):
        head = self.project()
        cancelled = self.propose(self.a, head, {"c.txt": b"1"}, "c")["transaction_id"]
        self.ws.cancel(self.a, cancelled)
        rejected = self._verified(head, "r", tests=["fail"])
        verified = self._verified(head, "v")
        for tid, state in (
            (cancelled, "CANCELLED"),
            (rejected, "REJECTED"),
            (verified, "VERIFIED"),
        ):
            with self.subTest(state=state):
                self.assertEqual(code_of(self.ws.promote, self.a, tid), "APPROVAL_REQUIRED")
                self.assertEqual(self.ws.proposal(tid)["state"], state)

    def test_reconcile_superseded_by_a_cancel_does_not_resurrect(self):
        head = self.project()
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k")["transaction_id"]

        def fault(point):
            if point == "reconcile_ready":
                self.ws.cancel(self.a, tid)

        self.ws.close()
        self.ws = self.open(fault=fault)
        result = self.ws.reconcile(self.a, tid)
        self.assertEqual(result["status"], "SUPERSEDED")
        self.assertEqual(self.ws.proposal(tid)["state"], "CANCELLED")
        self.assertIsNone(self.ws.proposal(tid)["candidate_hash"])

    def test_verify_superseded_while_the_checks_run(self):
        head = self.project()
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k", tests=["ok"])["transaction_id"]

        def runner(argv, cwd, env, timeout):
            self.ws.cancel(self.a, tid)
            return 0, "ok"

        self.ws.close()
        self.ws = self.open(runner=runner)
        self.ws.reconcile(self.a, tid)
        result = self.ws.verify(self.checker, tid)
        self.assertEqual(result["status"], "SUPERSEDED")
        self.assertEqual(self.ws.proposal(tid)["state"], "CANCELLED")
        self.assertEqual(self.ws.receipts(tid), [])

    def test_approve_is_bound_to_the_candidate_seen_before_the_check(self):
        head = self.project()
        tid = self._verified(head)

        def check(proposal, by):
            self.ws._conn.execute(
                "UPDATE proposals SET candidate_hash='sha256:altro' WHERE transaction_id=?",
                (proposal["transaction_id"],),
            )
            return True

        self.ws.close()
        self.ws = self.open(approval_check=check)
        self.assertEqual(code_of(self.ws.approve, self.boss, tid, "capo"), "APPROVAL_REQUIRED")
        self.assertEqual(self.ws.proposal(tid)["state"], "VERIFIED")
        self.assertIsNone(self.ws.proposal(tid)["approved_by"])

    def test_after_a_spec_change_the_proposal_can_still_be_promoted(self):
        head = self.project()
        self.ws.set_spec(self.boss, "p", "S1", "versione uno")
        tid = self._verified(head, spec_id="S1")
        self.ws.approve(self.boss, tid, "capo")
        self.ws.set_spec(self.boss, "p", "S1", "versione due")
        self.assertEqual(self.ws.proposal(tid)["state"], "STALE")
        self.assertEqual(self.ws.reconcile(self.a, tid)["status"], "CANDIDATE")
        self.assertEqual(self.ws.verify(self.checker, tid)["state"], "VERIFIED")
        self.ws.approve(self.boss, tid, "capo")
        self.assertFalse(self.ws.promote(self.a, tid)["replayed"])
        self.assertNotEqual(self.ws.head("p"), head)


class TestRollbackTargets(LiveCase):
    def test_rollback_only_to_a_past_head_of_the_same_project(self):
        head = self.project()
        self.project({"q.txt": b"q"}, name="q")
        first = self.propose(self.a, head, {"n.txt": b"1"}, "k1")["transaction_id"]
        self.land(self.a, first)
        middle = self.ws.head("p")
        second = self.propose(self.a, middle, {"n.txt": b"2"}, "k2")["transaction_id"]
        self.land(self.a, second)
        pending = self.propose(self.a, self.ws.head("p"), {"z.txt": b"z"}, "k3")
        candidate = self.ws.reconcile(self.a, pending["transaction_id"])["candidate_hash"]
        for target in (candidate, self.ws.head("q")):
            with self.subTest(target=target):
                self.assertEqual(
                    code_of(self.ws.rollback, self.a, "p", target, "capo"), "POLICY_DENIED"
                )
        self.ws.rollback(self.a, "p", middle, "capo")
        self.assertEqual(self.ws.read_file("p", "n.txt"), b"1")
        self.ws.rollback(self.a, "p", head, "capo")
        self.assertEqual(self.ws.head("p"), head)


class TestSymbolClaims(LiveCase):
    def _land_with(self, who, head, writes, key, claim):
        tid = self.propose(who, head, writes, key, claims=[claim])["transaction_id"]
        self.ws.reconcile(who, tid)
        self.ws.verify(self.checker, tid)
        self.ws.approve(self.boss, tid, "capo")
        return self.ws.promote(who, tid)

    def test_ws01_exclusive_claims_on_distinct_symbols_do_not_block(self):
        head = self.project()
        on_f = self.ws.claim(self.a, "p", "m.py::f", "EDIT_EXCLUSIVE", "T")
        on_g = self.ws.claim(self.b, "p", "m.py::g", "EDIT_EXCLUSIVE", "T")
        one = {"m.py": SRC.replace("return 1", "return 10").encode()}
        two = {"m.py": SRC.replace("return 2", "return 20").encode()}
        self.assertFalse(self._land_with(self.a, head, one, "k1", on_f)["replayed"])
        self.assertFalse(self._land_with(self.b, head, two, "k2", on_g)["replayed"])
        text = self.ws.read_file("p", "m.py").decode()
        self.assertIn("return 10", text)
        self.assertIn("return 20", text)

    def test_the_whole_file_collides_with_its_symbols(self):
        self.project()
        self.ws.claim(self.a, "p", "m.py::f", "EDIT_EXCLUSIVE", "T")
        self.assertEqual(
            code_of(self.ws.claim, self.b, "p", "m.py", "EDIT_EXCLUSIVE", "T"), "POLICY_DENIED"
        )
        self.ws.claim(self.b, "p", "n.py", "EDIT_EXCLUSIVE", "T")
        self.assertEqual(
            code_of(self.ws.claim, self.a, "p", "n.py::h", "EDIT_EXCLUSIVE", "T"), "POLICY_DENIED"
        )

    def test_a_whole_file_claim_or_a_module_change_blocks_the_promotion(self):
        head = self.project()
        self.ws.claim(self.b, "p", "m.py::g", "EDIT_EXCLUSIVE", "T")
        writes = {"m.py": ("import os\n" + SRC).encode()}  # fuori da ogni funzione: tutto il file
        tid = self.propose(self.a, head, writes, "k")["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.ws.verify(self.checker, tid)
        self.ws.approve(self.boss, tid, "capo")
        self.assertEqual(code_of(self.ws.promote, self.a, tid), "FENCING_REJECTED")
        self.assertEqual(sorted(GATES), ["fail", "ok"])


class TestSecondReview(LiveCase):
    """Seconda revisione della PR #27: viste annidate, analisi fuori transazione, nomi ripetuti."""

    def test_view_only_as_a_new_name_directly_in_the_views_folder(self):
        self.project()
        self.ws.view(self.b, "p", "uno")
        for dest in ("uno/tests", "nuova/sotto", self.ws.views_dir / "uno" / "x"):
            with self.subTest(dest=str(dest)):
                self.assertEqual(code_of(self.ws.view, self.b, "p", dest), "INVALID_PATH")
        self.assertFalse((self.ws.views_dir / "uno" / "tests").exists())
        self.assertFalse((self.ws.views_dir / "nuova").exists())
        (self.ws.views_dir / "vuota").mkdir()
        self.assertEqual(code_of(self.ws.view, self.b, "p", "vuota"), "POLICY_DENIED")

    def test_a_refused_view_leaves_no_folder(self):
        head = self.project()
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k")["transaction_id"]
        candidate = self.ws.reconcile(self.a, tid)["candidate_hash"]
        self.assertEqual(
            code_of(self.ws.view, self.b, "p", "c", revision=candidate), "POLICY_DENIED"
        )
        self.assertFalse((self.ws.views_dir / "c").exists())

    def test_touched_symbols_are_read_outside_the_write_transaction(self):
        from unittest import mock

        from ryzhuk_os import weave_live_promote as weave_live  # S10b: la promozione sta qui

        head = self.project()
        seen = []
        real = weave_live.touched_symbols

        def spy(*args):
            seen.append(self.ws._conn.in_transaction)
            return real(*args)

        tid = self.propose(
            self.a, head, {"m.py": SRC.replace("return 1", "return 10").encode()}, "k"
        )
        with mock.patch.object(weave_live, "touched_symbols", spy):
            self.land(self.a, tid["transaction_id"])
        self.assertEqual(seen, [False])

    def test_a_candidate_changed_before_the_commit_is_not_promoted(self):
        head = self.project()
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k")["transaction_id"]

        def fault(point):
            if point == "before_commit":
                self.ws._conn.execute(
                    "UPDATE proposals SET candidate_hash='altro' WHERE transaction_id=?", (tid,)
                )

        self.ws.close()
        self.ws = self.open(fault=fault)
        self.ws.reconcile(self.a, tid)
        self.ws.verify(self.checker, tid)
        self.ws.approve(self.boss, tid, "capo")
        self.assertEqual(code_of(self.ws.promote, self.a, tid), "APPROVAL_REQUIRED")
        self.assertEqual(self.ws.head("p"), head)

    def test_repeated_function_names_count_as_the_whole_file(self):
        from ryzhuk_os.weave_live_rules import touched_symbols

        before = b"def f():\n    return 1\n\n\ndef g():\n    return 2\n"
        twice = before + b"\n\ndef f():\n    return 3\n"
        self.assertIsNone(touched_symbols("m.py", twice, twice.replace(b"return 3", b"return 4")))
        self.assertIsNone(touched_symbols("m.py", before, twice))
        from ryzhuk_os.weave_live_rules import _changed_functions

        self.assertIsNone(_changed_functions(twice.decode(), twice.decode().replace("3", "4")))
        self.assertEqual(
            touched_symbols("m.py", before, before.replace(b"return 2", b"return 5")), {"g"}
        )
