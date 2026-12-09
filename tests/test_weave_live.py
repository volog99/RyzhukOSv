"""Live Workspace (SPEC Weave 003 §1-5, §7, §9, §10): testa unica, stesso file, claim, protezioni."""

import os
import threading
from pathlib import Path

from ryzhuk_os.weave_live import revision_id
from ryzhuk_os.weave_live_fs import LiveError, scan_directory
from tests.weave_live_support import GATES, SRC, LiveCase, agent


def code_of(call, *args, **kw):
    try:
        call(*args, **kw)
    except LiveError as error:
        return error.code
    return ""


class TestSameFile(LiveCase):
    def test_ws01_two_patches_on_distinct_symbols_keep_both(self):
        head = self.project()
        one = self.propose(
            self.a, head, {"m.py": SRC.replace("return 1", "return 10").encode()}, "k1"
        )
        two = self.propose(
            self.b, head, {"m.py": SRC.replace("return 2", "return 20").encode()}, "k2"
        )
        self.land(self.a, one["transaction_id"])
        self.assertEqual(self.ws.reconcile(self.b, two["transaction_id"])["merged"], ["m.py"])
        self.assertEqual(self.ws.verify(self.checker, two["transaction_id"])["state"], "VERIFIED")
        self.ws.approve(self.boss, two["transaction_id"], "capo")
        self.ws.promote(self.b, two["transaction_id"])
        text = self.ws.read_file("p", "m.py").decode()
        self.assertIn("return 10", text)
        self.assertIn("return 20", text)

    def test_ws02_same_function_is_never_overwritten_silently(self):
        head = self.project()
        one = self.propose(
            self.a, head, {"m.py": SRC.replace("return 1", "return 10").encode()}, "k1"
        )
        two = self.propose(
            self.b, head, {"m.py": SRC.replace("return 1", "return 99").encode()}, "k2"
        )
        self.land(self.a, one["transaction_id"])
        result = self.ws.reconcile(self.b, two["transaction_id"])
        self.assertEqual(result["status"], "CONFLICT")
        self.assertTrue(result["human_decision_required"])
        self.assertEqual(self.ws.proposal(two["transaction_id"])["state"], "CONFLICT")
        self.assertEqual(
            code_of(self.ws.verify, self.checker, two["transaction_id"]), "CONFLICT_UNRESOLVED"
        )
        self.assertIn("return 10", self.ws.read_file("p", "m.py").decode())
        self.assertNotIn("return 99", self.ws.read_file("p", "m.py").decode())

    def test_ws07_binary_and_migration_never_get_an_arbitrary_merge(self):
        head = self.project({"logo.png": b"\x89PNG0", "db/migrations/001.sql": b"a\nb\nc\n"})
        for name, first, second in (
            ("logo.png", b"\x89PNG1", b"\x89PNG2"),
            ("db/migrations/001.sql", b"A\nb\nc\n", b"a\nb\nC\n"),
        ):
            one = self.propose(self.a, head, {name: first}, "k1" + name)
            two = self.propose(self.b, head, {name: second}, "k2" + name)
            self.land(self.a, one["transaction_id"])
            self.assertEqual(self.ws.reconcile(self.b, two["transaction_id"])["status"], "CONFLICT")
            head = self.ws.head("p")

    def test_documents_with_disjoint_lines_compose(self):
        head = self.project({"SPEC.md": b"uno\n\ndue\n\ntre\n"})
        one = self.propose(self.a, head, {"SPEC.md": b"UNO\n\ndue\n\ntre\n"}, "k1")
        two = self.propose(self.b, head, {"SPEC.md": b"uno\n\ndue\n\nTRE\n"}, "k2")
        self.land(self.a, one["transaction_id"])
        self.assertEqual(self.ws.reconcile(self.b, two["transaction_id"])["status"], "CANDIDATE")

    def test_change_that_already_matches_head_is_no_change(self):
        head = self.project()
        one = self.propose(self.a, head, {"m.py": SRC.encode() + b"# x\n"}, "k1")
        two = self.propose(self.b, head, {"m.py": SRC.encode() + b"# x\n"}, "k2")
        self.land(self.a, one["transaction_id"])
        self.assertEqual(self.ws.reconcile(self.b, two["transaction_id"])["status"], "NO_CHANGE")


class TestCompareAndSwap(LiveCase):
    def _ready(self, who, head, writes, key):
        tid = self.propose(who, head, writes, key)["transaction_id"]
        self.ws.reconcile(who, tid)
        self.ws.verify(self.checker, tid)
        self.ws.approve(self.boss, tid, "capo")
        return tid

    def test_ws03_loser_gets_head_moved_and_rebuilds(self):
        head = self.project()
        one = self._ready(self.a, head, {"README.md": b"uno\n"}, "k1")
        two = self._ready(self.b, head, {"other.txt": b"due\n"}, "k2")
        self.ws.promote(self.a, one)
        self.assertEqual(code_of(self.ws.promote, self.b, two), "HEAD_MOVED")
        self.assertEqual(self.ws.proposal(two)["state"], "STALE")
        self.assertEqual(self.ws.reconcile(self.b, two)["status"], "CANDIDATE")
        self.ws.verify(self.checker, two)
        self.ws.approve(self.boss, two, "capo")
        self.ws.promote(self.b, two)
        self.assertEqual(self.ws.read_file("p", "README.md"), b"uno\n")
        self.assertEqual(self.ws.read_file("p", "other.txt"), b"due\n")
        self.assertEqual(len(self.ws.history("p")), 2)

    def test_ws03_threads_on_one_head_promote_only_once(self):
        head = self.project()
        tids = [self._ready(self.a, head, {f"f{i}.txt": b"x\n"}, f"k{i}") for i in range(4)]
        outcomes = []

        def go(tid):
            outcomes.append(code_of(self.ws.promote, self.a, tid))

        threads = [threading.Thread(target=go, args=(tid,)) for tid in tids]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(outcomes), ["", "HEAD_MOVED", "HEAD_MOVED", "HEAD_MOVED"])

    def test_head_is_the_hash_of_the_manifest(self):
        head = self.project()
        self.assertEqual(head, revision_id(self.ws.manifest("p")))
        self.assertEqual(self.project({"a": b"1"}, name="q"), revision_id(self.ws.manifest("q")))
        empty = self.project({}, name="vuoto")
        self.assertEqual(self.ws.manifest("vuoto"), {})
        self.assertEqual(empty, revision_id({}))

    def test_accepted_is_not_committed(self):
        head = self.project()
        tid = self._ready(self.a, head, {"n.txt": b"1"}, "k")
        self.assertEqual(self.ws.proposal(tid)["state"], "APPROVED")
        self.assertEqual(self.ws.head("p"), head)

    def test_refresh_reports_a_moved_head_at_the_checkpoint(self):
        head = self.project()
        session = self.ws.open_session(self.b, "p", "T")
        self.assertEqual(session["head_revision"], head)
        self.assertFalse(self.ws.refresh(session["session_id"])["moved"])
        self.land(self.a, self.propose(self.a, head, {"n.txt": b"1"}, "k")["transaction_id"])
        moved = self.ws.refresh(session["session_id"])
        self.assertTrue(moved["moved"])
        self.assertEqual(moved["head_revision"], self.ws.head("p"))
        self.assertEqual(code_of(self.ws.open_session, self.a, "p", " "), "POLICY_DENIED")


class TestClaims(LiveCase):
    def _approved(self, head, claim, key="k"):
        tid = self.propose(self.a, head, {"m.py": SRC.encode() + b"#\n"}, key, claims=[claim])
        tid = tid["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.ws.verify(self.checker, tid)
        self.ws.approve(self.boss, tid, "capo")
        return tid

    def test_ws06_expired_lease_rejects_the_old_worker_even_when_back(self):
        head = self.project()
        claim = self.ws.claim(self.a, "p", "m.py", "EDIT_EXCLUSIVE", "T", ttl=10)
        tid = self._approved(head, claim)
        self.clock.now += 11
        self.assertEqual(
            code_of(self.ws.heartbeat, self.a, claim["claim_id"], claim["fencing_token"]),
            "CLAIM_EXPIRED",
        )
        self.assertEqual(code_of(self.ws.promote, self.a, tid), "CLAIM_EXPIRED")
        self.assertEqual(self.ws.head("p"), head)
        self.assertEqual(
            self.ws.proposal(tid)["writes"]["m.py"]["size"], len(SRC) + 2
        )  # il payload resta

    def test_reassigned_claim_raises_epoch_and_kills_the_old_token(self):
        head = self.project()
        old = self.ws.claim(self.a, "p", "m.py", "EDIT_EXCLUSIVE", "T")
        tid = self._approved(head, old)
        new = self.ws.reassign(agent("regia"), old["claim_id"], "b", approved_by="capo")
        self.assertGreater(new["epoch"], old["epoch"])
        self.assertGreater(new["fencing_token"], old["fencing_token"])
        self.assertEqual(
            code_of(self.ws.heartbeat, self.a, old["claim_id"], old["fencing_token"]),
            "FENCING_REJECTED",
        )
        self.assertEqual(code_of(self.ws.promote, self.a, tid), "FENCING_REJECTED")
        self.assertEqual(self.ws.head("p"), head)

    def test_a_foreign_exclusive_claim_blocks_a_proposal_without_claims(self):
        head = self.project()
        self.ws.claim(self.b, "p", "m.py::f", "EDIT_EXCLUSIVE", "T")
        writes = {"m.py": SRC.replace("return 1", "return 10").encode()}
        tid = self.propose(self.a, head, writes, "k")["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.ws.verify(self.checker, tid)
        self.ws.approve(self.boss, tid, "capo")
        self.assertEqual(code_of(self.ws.promote, self.a, tid), "FENCING_REJECTED")

    def test_expiry_then_new_claim_bumps_the_epoch(self):
        self.project()
        first = self.ws.claim(self.a, "p", "m.py", "EDIT_EXCLUSIVE", "T", ttl=5)
        self.clock.now += 6
        second = self.ws.claim(self.b, "p", "m.py", "EDIT_EXCLUSIVE", "T2")
        self.assertEqual(second["epoch"], first["epoch"] + 1)
        self.assertEqual(
            code_of(self.ws.heartbeat, self.a, first["claim_id"], first["fencing_token"]),
            "CLAIM_EXPIRED",
        )
        self.assertEqual([c["state"] for c in self.ws.claims("p")], ["expired", "active"])

    def test_exclusive_blocks_exclusive_but_propose_coexists(self):
        self.project()
        self.ws.claim(self.a, "p", "m.py", "EDIT_EXCLUSIVE", "T")
        self.assertEqual(
            code_of(self.ws.claim, self.b, "p", "m.py", "EDIT_EXCLUSIVE", "T"), "POLICY_DENIED"
        )
        self.assertEqual(self.ws.claim(self.b, "p", "m.py", "PROPOSE", "T")["mode"], "PROPOSE")

    def test_renewal_keeps_the_same_token_and_heartbeat_extends(self):
        self.project()
        one = self.ws.claim(self.a, "p", "m.py", "PROPOSE", "T", ttl=10)
        again = self.ws.claim(self.a, "p", "m.py", "PROPOSE", "T")
        self.assertEqual(again["fencing_token"], one["fencing_token"])
        self.clock.now += 5
        beat = self.ws.heartbeat(self.a, one["claim_id"], one["fencing_token"], ttl=100)
        self.assertEqual(beat["lease_until"], 1105.0)
        self.assertEqual(
            code_of(self.ws.heartbeat, self.b, one["claim_id"], one["fencing_token"]),
            "FENCING_REJECTED",
        )
        released = self.ws.release(self.a, one["claim_id"], one["fencing_token"])
        self.assertEqual(released["state"], "released")

    def test_empty_values_are_rejected_with_a_reason(self):
        self.project()
        self.assertEqual(code_of(self.ws.claim, self.a, "p", "", "PROPOSE", "T"), "INVALID_PATH")
        self.assertEqual(code_of(self.ws.claim, self.a, "p", "m.py", "", "T"), "POLICY_DENIED")
        self.assertEqual(code_of(self.ws.reassign, self.boss, "nessuno", ""), "POLICY_DENIED")
        self.assertEqual(
            code_of(self.ws.reassign, agent("regia"), "nessuno", "x", approved_by="capo"),
            "CLAIM_EXPIRED",
        )


class TestProtections(LiveCase):
    def test_ws09_dangerous_paths_are_blocked(self):
        head = self.project()
        paths = ["../x", "/etc/passwd", "C:/x", ".git/config", "a/.GIT/x", "a:b", "CON", "aux.txt"]
        paths += ["gate.py.", "x /y", "GIT~1/c", "a//b", "a\x00b", "", "  ", "a/../../b"]
        for index, path in enumerate(paths):
            with self.subTest(path=path):
                code = code_of(self.propose, self.a, head, {path: b"x"}, f"k{index}")
                self.assertIn(code, ("INVALID_PATH", "POLICY_DENIED"))
        self.assertEqual(self.ws.head("p"), head)

    def test_protected_files_and_secrets_are_policy_denied(self):
        head = self.project()
        cases = [("gate.py", b"x"), ("sub/permissions.py", b"x"), (".env", b"A=1")]
        cases += [
            ("data/x.db", b"x"),
            ("n.txt", b"-----BEGIN PRIVATE KEY-----"),
            ("weave_x.py", b"x"),
        ]
        for index, (path, data) in enumerate(cases):
            with self.subTest(path=path):
                self.assertEqual(
                    code_of(self.propose, self.a, head, {path: data}, f"k{index}"), "POLICY_DENIED"
                )

    def test_case_collision_is_blocked(self):
        head = self.project({"foo.ts": b"1"})
        self.assertEqual(code_of(self.propose, self.a, head, {"Foo.ts": b"2"}, "k"), "INVALID_PATH")
        self.assertEqual(
            code_of(self.propose, self.a, head, {"x.ts": b"2", "X.ts": b"3"}, "k2"), "INVALID_PATH"
        )
        self.assertEqual(
            code_of(self.ws.create_project, self.boss, "q", {"a.ts": b"1", "A.ts": b"1"}),
            "INVALID_PATH",
        )

    def test_oversize_and_missing_fields(self):
        head = self.project()
        self.assertEqual(
            code_of(self.propose, self.a, head, {"big.bin": b"x" * 2_000_001}, "k"), "POLICY_DENIED"
        )
        self.assertEqual(code_of(self.propose, self.a, head, {}, "k2"), "POLICY_DENIED")
        self.assertEqual(code_of(self.propose, self.a, head, {"a": b"1"}, " "), "POLICY_DENIED")
        self.assertEqual(
            code_of(self.propose, self.a, "sha256:nope", {"a": b"1"}, "k3"), "STALE_BASE"
        )
        self.assertEqual(
            code_of(self.propose, self.a, head, {"a": b"1"}, "k4", tests=["rm -rf"]),
            "POLICY_DENIED",
        )
        self.assertEqual(code_of(self.ws.create_project, self.boss, " "), "POLICY_DENIED")
        self.assertEqual(
            code_of(self.ws.create_project, self.boss, "p"), "POLICY_DENIED"
        )  # esiste gia'

    def test_scan_refuses_symlinks_and_special_files(self):
        target = self.sources / "src"
        target.mkdir()
        (target / "ok.txt").write_text("x")
        (target / ".git").mkdir()
        (target / ".git" / "config").write_text("x")
        self.assertEqual(sorted(scan_directory(target)), ["ok.txt"])  # .git non e' contenuto
        try:
            os.symlink(target / "ok.txt", target / "link.txt")
        except (OSError, NotImplementedError):
            self.skipTest("collegamenti simbolici non disponibili")
        self.assertEqual(code_of(scan_directory, target), "INVALID_PATH")
        self.assertEqual(code_of(self.ws.import_directory, self.boss, "z", target), "INVALID_PATH")

    def test_hardlink_in_scan_is_refused(self):
        target = self.sources / "src2"
        target.mkdir()
        (target / "a.txt").write_text("x")
        try:
            os.link(target / "a.txt", target / "b.txt")
        except (OSError, NotImplementedError):
            self.skipTest("hardlink non disponibili")
        self.assertEqual(code_of(scan_directory, target), "INVALID_PATH")

    def test_import_leaves_secrets_and_data_out(self):
        target = self.sources / "src4"
        (target / "data").mkdir(parents=True)
        (target / "data" / "x.db").write_bytes(b"d")
        (target / ".env").write_bytes(b"K=1")
        (target / "ok.txt").write_bytes(b"ok")
        self.ws.import_directory(self.boss, "z4", target)
        self.assertEqual(sorted(self.ws.manifest("z4")), ["ok.txt"])

    def test_import_keeps_bytes_and_line_endings(self):
        target = self.sources / "src3"
        target.mkdir()
        (target / "w.txt").write_bytes(b"a\r\nb\r\n")
        head = self.ws.import_directory(self.boss, "z", target)
        self.assertEqual(self.ws.read_file("z", "w.txt"), b"a\r\nb\r\n")
        self.assertEqual(head, revision_id(self.ws.manifest("z")))

    def test_view_hides_secrets_and_projection_drops_removed_files(self):
        head = self.project({"m.py": b"x", ".env": b"K=1", "data/a.db": b"d", "keep.txt": b"k"})
        view = self.ws.view(self.b, "p", "vista")
        self.assertEqual(sorted(view["hidden"]), [".env", "data/a.db"])
        self.assertTrue((Path(view["path"]) / "keep.txt").exists())
        self.assertFalse((Path(view["path"]) / ".env").exists())
        out = self.base / "proj"
        self.ws.project("p", out)
        self.assertTrue((out / "keep.txt").exists())
        tid = self.propose(self.a, head, {"keep.txt": None}, "k")["transaction_id"]
        self.land(self.a, tid)
        self.ws.project("p", out)
        self.assertFalse((out / "keep.txt").exists())
        self.assertTrue((out / "m.py").exists())


class TestVerificationAndApproval(LiveCase):
    def test_failed_gate_rejects_and_receipts_are_gateway_signed(self):
        head = self.project()
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k", tests=["ok", "fail"])[
            "transaction_id"
        ]
        self.ws.reconcile(self.a, tid)
        result = self.ws.verify(self.checker, tid)
        self.assertEqual((result["state"], result["code"]), ("REJECTED", "GATE_FAILED"))
        self.assertEqual({r["executor"] for r in result["receipts"]}, {"gateway"})
        self.assertEqual(code_of(self.ws.approve, self.boss, tid, "capo"), "APPROVAL_REQUIRED")

    def test_receipts_carry_the_candidate_hash(self):
        head = self.project()
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k", tests=["ok"])["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.ws.verify(self.checker, tid)
        candidate = self.ws.proposal(tid)["candidate_hash"]
        rows = self.ws.receipts(tid)
        self.assertEqual({r["candidate_hash"] for r in rows}, {candidate})
        self.assertEqual({r["gate"] for r in rows}, {"integrity", "ok"})

    def test_proposer_cannot_approve_and_approval_needs_a_check(self):
        head = self.project()
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k")["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.ws.verify(self.checker, tid)
        self.assertEqual(code_of(self.ws.approve, self.boss, tid, "a"), "APPROVAL_REQUIRED")
        self.assertEqual(code_of(self.ws.approve, self.boss, tid, "intruso"), "APPROVAL_REQUIRED")
        self.assertEqual(code_of(self.ws.promote, self.a, tid), "APPROVAL_REQUIRED")
        bare = self.open(approval_check=None)
        self.assertEqual(code_of(bare.approve, self.boss, tid, "capo"), "APPROVAL_REQUIRED")
        bare.close()

    def test_ws08_spec_change_after_tests_invalidates_the_receipts(self):
        head = self.project()
        self.ws.set_spec(self.boss, "p", "S1", "versione uno")
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k", spec_id="S1")["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.ws.verify(self.checker, tid)
        self.ws.approve(self.boss, tid, "capo")
        self.ws.set_spec(self.boss, "p", "S1", "versione due")
        self.assertEqual(self.ws.proposal(tid)["state"], "STALE")
        self.assertEqual(code_of(self.ws.promote, self.a, tid), "APPROVAL_REQUIRED")
        self.assertEqual(self.ws.head("p"), head)

    def test_spec_hash_is_checked_inside_promotion_too(self):
        head = self.project()
        self.ws.set_spec(self.boss, "p", "S1", "uno")
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k", spec_id="S1")["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.ws.verify(self.checker, tid)
        self.ws.approve(self.boss, tid, "capo")
        self.ws._conn.execute("UPDATE specs SET spec_hash='sha256:altro' WHERE spec_id='S1'")
        self.assertEqual(code_of(self.ws.promote, self.a, tid), "SPEC_STALE")
        self.assertEqual(
            code_of(self.propose, self.a, head, {"z": b"1"}, "k2", spec_id="ignoto"), "SPEC_STALE"
        )

    def test_idempotent_proposal_returns_the_same_one(self):
        head = self.project()
        one = self.propose(self.a, head, {"n.txt": b"1"}, "k")
        self.assertEqual(
            self.propose(self.a, head, {"n.txt": b"1"}, "k")["transaction_id"],
            one["transaction_id"],
        )
        self.assertEqual(code_of(self.propose, self.a, head, {"n.txt": b"2"}, "k"), "POLICY_DENIED")

    def test_ws10_rollback_restores_content_and_keeps_the_audit(self):
        head = self.project()
        tid = self.propose(self.a, head, {"README.md": b"cambiato\n"}, "k")["transaction_id"]
        self.land(self.a, tid)
        self.assertEqual(code_of(self.ws.rollback, self.a, "p", head, "a"), "APPROVAL_REQUIRED")
        self.assertEqual(
            code_of(self.ws.rollback, self.boss, "p", head, "intruso"), "APPROVAL_REQUIRED"
        )
        self.ws.rollback(self.a, "p", head, "capo", reason="errore")
        self.assertEqual(self.ws.head("p"), head)
        self.assertEqual(self.ws.read_file("p", "README.md"), b"# t\n")
        kinds = [(row["kind"], row["decided_by"]) for row in self.ws.history("p")]
        self.assertEqual(kinds, [("promote", "capo"), ("rollback", "capo")])
        self.assertEqual(self.ws.proposal(tid)["state"], "PROMOTED")
        self.assertEqual(code_of(self.ws.rollback, self.a, "p", head, "capo"), "POLICY_DENIED")
        self.assertEqual(code_of(self.ws.rollback, self.a, "p", "sha256:no", "capo"), "STALE_BASE")


class TestPermissionsAndEvents(LiveCase):
    def test_every_action_needs_the_permission_and_is_audited(self):
        head = self.project()
        nobody = agent("zero", allowed=False)
        calls = [
            lambda: self.ws.create_project(nobody, "x"),
            lambda: self.ws.open_session(nobody, "p", "T"),
            lambda: self.ws.claim(nobody, "p", "m.py", "PROPOSE", "T"),
            lambda: self.propose(nobody, head, {"a": b"1"}, "k"),
            lambda: self.ws.view(nobody, "p", self.base / "v"),
            lambda: self.ws.set_spec(nobody, "p", "S", "t"),
            lambda: self.ws.reconcile(nobody, "tx-x"),
            lambda: self.ws.verify(nobody, "tx-x"),
            lambda: self.ws.approve(nobody, "tx-x", "capo"),
            lambda: self.ws.promote(nobody, "tx-x"),
            lambda: self.ws.rollback(nobody, "p", head, "capo"),
            lambda: self.ws.cancel(nobody, "tx-x"),
        ]
        for call in calls:
            self.assertEqual(code_of(call), "POLICY_DENIED")
        rows = self.store.audit(kind="weave_scrittura")
        self.assertEqual([r["outcome"] for r in rows].count("rifiutato"), len(calls))
        self.assertEqual(self.ws.head("p"), head)

    def test_the_permission_is_off_by_default(self):
        from ryzhuk_os import permissions

        self.assertEqual(permissions.BY_KEY["weave_scrittura"].default, permissions.OFF)

    def test_events_have_a_monotonic_cursor_and_report_a_reset(self):
        head = self.project()
        self.land(self.a, self.propose(self.a, head, {"n.txt": b"1"}, "k")["transaction_id"])
        first = self.ws.events("p")
        seqs = [e["seq"] for e in first["events"]]
        self.assertEqual(seqs, sorted(seqs))
        self.assertIn("head.promoted", [e["kind"] for e in first["events"]])
        self.assertEqual(self.ws.events("p", after=first["next_after"])["events"], [])
        self.assertTrue(self.ws.events("p", after=10_000)["reset"])
        self.assertFalse(first["reset"])

    def test_on_event_failure_does_not_stop_the_work(self):
        def boom(_event):
            raise RuntimeError("registro guasto")

        self.ws.close()
        self.ws = self.open(on_event=boom)
        head = self.project()
        self.land(self.a, self.propose(self.a, head, {"n.txt": b"1"}, "k")["transaction_id"])
        self.assertNotEqual(self.ws.head("p"), head)

    def test_gc_keeps_referenced_blobs_and_drops_orphans(self):
        head = self.project()
        orphan = self.ws.blobs.put(b"orfano")
        dropped = self.propose(self.a, head, {"x.txt": b"scartato"}, "k1")["transaction_id"]
        kept = self.propose(self.a, head, {"y.txt": b"vivo"}, "k2")["transaction_id"]
        self.ws.cancel(self.a, dropped)
        self.assertEqual(self.ws.gc(grace_seconds=10**9), 0)  # tutto troppo recente
        self.assertEqual(self.ws.gc(grace_seconds=0), 2)
        self.assertFalse(self.ws.blobs.has(orphan))
        self.land(self.a, kept)
        self.assertEqual(self.ws.read_file("p", "y.txt"), b"vivo")
        self.assertEqual(self.ws.read_file("p", "m.py"), SRC.encode())

    def test_gate_names_are_fixed_by_the_owner(self):
        self.assertEqual(sorted(GATES), ["fail", "ok"])
