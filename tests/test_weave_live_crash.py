"""Transazione e ripartenza del Live Workspace (SPEC Weave 003 §6; WS-04, WS-05) e prove del §12.5/§12.6."""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

from tests.test_weave_live import code_of
from tests.weave_live_support import GATES, PY, LiveCase

ROOT = Path(__file__).resolve().parents[1]


class Killed(BaseException):
    """Simula la morte del processo: nessun `except Exception` la ferma."""


def kill_at(point):
    def fault(name):
        if name == point:
            raise Killed(point)

    return fault


class TestCrashRecovery(LiveCase):
    def _approved(self, head, key="k", writes=None):
        tid = self.propose(self.a, head, writes or {"n.txt": b"1"}, key)["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.ws.verify(self.checker, tid)
        self.ws.approve(self.boss, tid, "capo")
        return tid

    def _crash(self, point, action):
        """Riapre il Workspace con un arresto al punto indicato, lo lascia cadere e lo riapre sano."""
        self.ws.close()
        self.ws = self.open(fault=kill_at(point))
        with self.assertRaises(Killed):
            action(self.ws)
        self.ws.close()
        self.ws = self.open()

    def test_ws04_crash_between_blobs_and_proposal_leaves_no_partial_head(self):
        head = self.project()
        self._crash("after_blobs", lambda ws: self.propose_with(ws, head))
        self.assertEqual(self.ws.head("p"), head)
        self.assertEqual(self.ws.recovery["queued_proposals"], 0)
        self.assertEqual(self.ws.gc(grace_seconds=0), 1)  # il blob orfano si toglie
        self.assertEqual(self.ws.manifest("p"), self.ws.manifest("p", head))

    def propose_with(self, ws, head):
        return ws.propose(
            self.a, "p", task_id="T", base_revision=head, intent="i",
            writes={"x.txt": b"orfano"}, idempotency_key="kk",
        )  # fmt: skip

    def test_ws04_crash_before_commit_keeps_the_proposal_queued(self):
        head = self.project()
        tid = self._approved(head)
        self._crash("before_commit", lambda ws: ws.promote(self.a, tid))
        self.assertEqual(self.ws.head("p"), head)
        self.assertEqual(self.ws.proposal(tid)["state"], "APPROVED")
        self.assertEqual(self.ws.recovery["queued_proposals"], 1)
        self.ws.promote(self.a, tid)
        self.assertNotEqual(self.ws.head("p"), head)

    def test_ws04_crash_inside_the_transaction_rolls_everything_back(self):
        head = self.project()
        tid = self._approved(head)
        before = len(self.ws.pending_events())
        self._crash("in_transaction", lambda ws: ws.promote(self.a, tid))
        self.assertEqual(self.ws.head("p"), head)
        self.assertEqual(self.ws.history("p"), [])
        self.assertEqual(len(self.ws.pending_events()), before)
        self.assertEqual(self.ws.proposal(tid)["state"], "APPROVED")

    def test_ws05_crash_after_promotion_outbox_reissues_without_double_commit(self):
        head = self.project()
        tid = self._approved(head)
        self._crash("after_commit", lambda ws: ws.promote(self.a, tid))
        new_head = self.ws.head("p")
        self.assertNotEqual(new_head, head)
        pending = [e for e in self.ws.pending_events() if e["kind"] == "head.promoted"]
        self.assertEqual(len(pending), 1)
        again = self.ws.promote(
            self.a, tid
        )  # il client riprova: stessa risposta, nessun secondo commit
        self.assertTrue(again["replayed"])
        self.assertEqual(self.ws.head("p"), new_head)
        self.assertEqual(len(self.ws.history("p")), 1)
        seen = []
        self.ws.dispatch(seen.append)
        self.assertEqual([e["kind"] for e in seen].count("head.promoted"), 1)
        self.assertEqual(self.ws.dispatch(seen.append), 0)

    def test_outbox_is_at_least_once_and_consumers_dedupe_by_event_id(self):
        head = self.project()
        self.land(self.a, self.propose(self.a, head, {"n.txt": b"1"}, "k")["transaction_id"])
        got = []

        def flaky(event):
            got.append(event["event_id"])
            raise RuntimeError("il consumatore e' caduto dopo aver letto")

        self.assertEqual(self.ws.dispatch(flaky), 0)
        self.assertGreater(self.ws.dispatch(lambda e: got.append(e["event_id"])), 0)
        self.assertGreater(len(got), len(set(got)))  # ripetuto: capita
        self.assertEqual(
            len(set(got)), len(self.ws.events("p")["events"])
        )  # ma l'id lo rende innocuo

    def test_real_process_death_after_commit(self):
        head = self.project()
        tid = self._approved(head)
        self.ws.close()
        script = textwrap.dedent(
            """
            import os, sys, tempfile
            from pathlib import Path
            from ryzhuk_os.gate import Gate
            from ryzhuk_os.store import Store
            from ryzhuk_os.weave_live import LiveWorkspace
            state, tid = sys.argv[1], sys.argv[2]
            store = Store(Path(tempfile.mkdtemp()) / "h.sqlite3")
            def fault(name):
                if name == "after_commit":
                    os._exit(7)
            ws = LiveWorkspace(state, gate=Gate(store, lambda e: None), fault=fault)
            agent = {"id": "a", "name": "a", "params": {"permessi": {"weave_scrittura": "on"}}}
            ws.promote(agent, tid)
            """
        )
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        done = subprocess.run(
            [PY, "-c", script, str(self.base / "state"), tid], env=env, cwd=ROOT, timeout=60
        )
        self.assertEqual(done.returncode, 7)
        self.ws = self.open()
        self.assertNotEqual(self.ws.head("p"), head)
        self.assertEqual(len(self.ws.history("p")), 1)
        self.assertEqual(
            len([e for e in self.ws.pending_events() if e["kind"] == "head.promoted"]), 1
        )
        self.assertTrue(self.ws.promote(self.a, tid)["replayed"])

    def test_recovery_cleans_temporary_files_and_reports_missing_blobs(self):
        head = self.project()
        leftovers = self.base / "state" / "blobs" / "ab"
        leftovers.mkdir(parents=True, exist_ok=True)
        (leftovers / ".tmp-weave-xyz").write_bytes(b"mezzo")
        entry = self.ws.manifest("p")["m.py"]
        self.ws.close()
        (self.base / "state" / "blobs" / entry["sha256"][:2] / entry["sha256"]).unlink()
        self.ws = self.open()
        report = self.ws.recovery
        self.assertEqual(report["cleaned_temporary"], 1)
        self.assertTrue(report["damaged"])
        self.assertEqual(report["missing_blobs"], ["p:m.py"])
        self.assertEqual(code_of(self.ws.read_file, "p", "m.py"), "BLOB_MISSING")
        self.assertEqual(self.ws.head("p"), head)
        self.assertEqual(self.ws.read_file("p", "README.md"), b"# t\n")

    def test_corrupted_blob_is_detected_not_trusted(self):
        self.project()
        entry = self.ws.manifest("p")["README.md"]
        path = self.ws.blobs.path(entry["sha256"])
        path.write_bytes(b"manomesso")
        self.assertEqual(code_of(self.ws.read_file, "p", "README.md"), "BLOB_MISSING")

    def test_missing_candidate_blob_blocks_the_promotion(self):
        head = self.project()
        tid = self._approved(head, writes={"n.txt": b"unico"})
        self.ws.blobs.path(self.ws.proposal(tid)["candidate"]["n.txt"]["sha256"]).unlink()
        self.assertEqual(code_of(self.ws.promote, self.a, tid), "BLOB_MISSING")
        self.assertEqual(self.ws.head("p"), head)

    def test_state_survives_a_restart_and_the_projection_is_rebuildable(self):
        head = self.project()
        claim = self.ws.claim(self.a, "p", "m.py", "EDIT_EXCLUSIVE", "T", ttl=500)
        tid = self._approved(head)
        self.ws.close()
        self.ws = self.open()
        self.assertEqual(self.ws.proposal(tid)["state"], "APPROVED")
        self.assertEqual(self.ws.claims("p")[0]["fencing_token"], claim["fencing_token"])
        later = self.ws.claim(self.b, "p", "README.md", "EDIT_EXCLUSIVE", "T")
        self.assertGreater(later["fencing_token"], claim["fencing_token"])
        out = self.base / "proj"
        self.ws.project("p", out)
        (out / "m.py").unlink()
        self.ws.project("p", out)  # dopo un arresto la cartella si ricrea dalla testa
        self.assertTrue((out / "m.py").exists())


class TestVerificationRunner(LiveCase):
    def test_commands_run_with_a_clean_environment_and_no_secrets(self):
        os.environ["RYZHUK_FAKE_SECRET"] = "chiave-finta"
        self.addCleanup(os.environ.pop, "RYZHUK_FAKE_SECRET", None)
        from ryzhuk_os.weave_live_verify import GateCommand

        probe = "import os,sys; sys.exit(9 if os.environ.get('RYZHUK_FAKE_SECRET') else 0)"
        self.ws.close()
        self.ws = self.open(gates={"env": GateCommand("env", (PY, "-c", probe))})
        head = self.project()
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k", tests=["env"])["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.assertEqual(self.ws.verify(self.checker, tid)["state"], "VERIFIED")

    def test_the_candidate_is_what_the_command_sees_and_a_timeout_fails(self):
        from ryzhuk_os.weave_live_verify import GateCommand

        look = "import sys; sys.exit(0 if open('n.txt').read()=='visto' else 5)"
        slow = "import time; time.sleep(30)"
        gates = {
            "look": GateCommand("look", (PY, "-c", look)),
            "slow": GateCommand("slow", (PY, "-c", slow), timeout=0.5),
        }
        self.ws.close()
        self.ws = self.open(gates=gates)
        head = self.project()
        one = self.propose(self.a, head, {"n.txt": b"visto"}, "k1", tests=["look"])[
            "transaction_id"
        ]
        two = self.propose(self.a, head, {"n.txt": b"visto"}, "k2", tests=["slow"])[
            "transaction_id"
        ]
        self.ws.reconcile(self.a, one)
        self.assertEqual(self.ws.verify(self.checker, one)["state"], "VERIFIED")
        self.ws.reconcile(self.a, two)
        result = self.ws.verify(self.checker, two)
        self.assertEqual(result["code"], "GATE_FAILED")
        slow_receipt = [r for r in self.ws.receipts(two) if r["gate"] == "slow"][0]
        self.assertIn("tempo massimo", self.ws.blobs.get(slow_receipt["log_sha"]).decode())

    def test_a_proposer_cannot_name_a_command_or_attest_a_result(self):
        head = self.project()
        self.assertEqual(
            code_of(self.propose, self.a, head, {"n.txt": b"1"}, "k", tests=["python -c 1"]),
            "POLICY_DENIED",
        )
        tid = self.propose(self.a, head, {"n.txt": b"1"}, "k2", tests=["fail"])["transaction_id"]
        self.ws.reconcile(self.a, tid)
        self.assertEqual(self.ws.verify(self.checker, tid)["code"], "GATE_FAILED")
        self.assertEqual(sorted(GATES), ["fail", "ok"])

    def test_altered_or_missing_receipts_block_an_approved_promotion(self):
        head = self.project()
        tampering = (
            "DELETE FROM receipts WHERE transaction_id=?",
            "UPDATE receipts SET passed=0 WHERE transaction_id=? AND gate='ok'",
            "UPDATE receipts SET candidate_hash='sha256:altro' WHERE transaction_id=?",
            "UPDATE receipts SET executor='proponente' WHERE transaction_id=?",
        )
        for number, sql in enumerate(tampering):
            with self.subTest(sql=sql):
                tid = self.propose(
                    self.a, head, {f"n{number}.txt": b"1"}, f"k{number}", tests=["ok"]
                )
                tid = tid["transaction_id"]
                self.ws.reconcile(self.a, tid)
                self.ws.verify(self.checker, tid)
                self.ws.approve(self.boss, tid, "capo")
                self.assertEqual(self.ws.proposal(tid)["state"], "APPROVED")
                self.ws._conn.execute(sql, (tid,))
                self.assertEqual(code_of(self.ws.promote, self.a, tid), "RECEIPT_MISMATCH")
                self.assertEqual(self.ws.head("p"), head)
