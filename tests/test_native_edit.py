"""Only Python standard-library tests; no external frameworks or network."""

import json
import multiprocessing
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.native_edit import STATE_DIR, EditConflict, NativeEditError, NativeEditor


def _worker(root, proposal, output):
    editor = NativeEditor(root)
    try:
        receipt = editor.apply(proposal, authorize=lambda _: True)
        output.put(("committed", receipt.transaction_id))
    except EditConflict:
        output.put(("conflict", ""))


class NativeEditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "code.py").write_text("old\n", encoding="utf-8")
        self.editor = NativeEditor(self.root)

    def proposal(self, agent="one"):
        return self.editor.propose_replace(
            work_order_id="work-1", agent_id=agent, path="code.py", search="old", replace=agent
        )

    def test_proposal_does_not_write_and_diff_available(self):
        p = self.proposal()
        self.assertEqual((self.root / "code.py").read_text(), "old\n")
        self.assertIn("+one", p.diff)

    def test_commit_and_rollback(self):
        p = self.proposal()
        receipt = self.editor.apply(p, authorize=lambda _: True)
        self.assertEqual((self.root / "code.py").read_text(), "one\n")
        self.assertEqual(receipt.status, "committed")
        rolled = self.editor.rollback(receipt, authorize=lambda _: True)
        self.assertEqual(rolled.status, "rolled_back")
        self.assertEqual((self.root / "code.py").read_text(), "old\n")
        self.assertTrue((self.root / STATE_DIR / (receipt.transaction_id + ".backup")).exists())

    def test_two_agents_stale_proposal_rejected(self):
        one, two = self.proposal("one"), self.proposal("two")
        self.editor.apply(one, authorize=lambda _: True)
        with self.assertRaises(EditConflict):
            self.editor.apply(two, authorize=lambda _: True)
        self.assertEqual((self.root / "code.py").read_text(), "one\n")

    def test_out_of_band_change_detected(self):
        proposal = self.proposal()
        (self.root / "code.py").write_text("other\n")
        with self.assertRaises(EditConflict):
            self.editor.apply(proposal, authorize=lambda _: True)

    def test_authorization_denial(self):
        with self.assertRaises(PermissionError):
            self.editor.apply(self.proposal(), authorize=lambda _: False)
        self.assertEqual((self.root / "code.py").read_text(), "old\n")

    def test_cannot_revert_over_other_agent_work(self):
        receipt = self.editor.apply(self.proposal(), authorize=lambda _: True)
        (self.root / "code.py").write_text("third\n")
        with self.assertRaises(EditConflict):
            self.editor.rollback(receipt, authorize=lambda _: True)

    def test_bad_paths_rejected(self):
        (self.root / "data").mkdir()
        (self.root / "data" / "secret.py").write_text("x")
        for bad in (
            "../escape",
            "/tmp/pwned",
            "data/secret.py",
            ".git/config",
            ".ryzhuk-native-edits/lock",
            "C:\\secret.txt",
            "a//b",
        ):
            with self.subTest(bad=bad), self.assertRaises(NativeEditError):
                self.editor.propose_write(
                    work_order_id="w", agent_id="a", path=bad, text="X", expected_sha256=None
                )

    def test_symlink_rejected(self):
        outside = self.root.parent / (self.root.name + "-outside")
        outside.write_text("secret")
        self.addCleanup(outside.unlink)
        (self.root / "link.py").symlink_to(outside)
        with self.assertRaises(NativeEditError):
            self.editor.propose_write(
                work_order_id="w", agent_id="a", path="link.py", text="X", expected_sha256=None
            )

    def test_oversized_file_is_rejected(self):
        (self.root / "code.py").write_bytes(b"a" * 2_000_001)
        with self.assertRaises(NativeEditError):
            self.proposal()

    def test_insecure_journal_directory_is_rejected(self):
        import os

        if os.name == "nt":
            self.skipTest("POSIX permissions test")
        state = self.root / STATE_DIR
        state.mkdir(mode=0o777)
        state.chmod(0o777)
        with self.assertRaises(NativeEditError):
            self.editor.apply(self.proposal(), authorize=lambda _: True)
        self.assertEqual((self.root / "code.py").read_text(), "old\n")

    def test_binary_rejected(self):
        (self.root / "code.py").write_bytes(b"\x00one")
        with self.assertRaises(NativeEditError):
            self.proposal()

    def test_new_file_create_and_revert(self):
        proposal = self.editor.propose_write(
            work_order_id="w", agent_id="a", path="new.py", text="hello\n", expected_sha256=None
        )
        receipt = self.editor.apply(proposal, authorize=lambda _: True)
        self.assertEqual((self.root / "new.py").read_text(), "hello\n")
        self.editor.rollback(receipt, authorize=lambda _: True)
        self.assertFalse((self.root / "new.py").exists())

    def test_recovery_prepared_journal(self):
        receipt = self.editor.apply(self.proposal(), authorize=lambda _: True)
        manifest = self.root / STATE_DIR / (receipt.transaction_id + ".json")
        record = json.loads(manifest.read_text())
        record["status"] = "prepared"
        manifest.write_text(json.dumps(record))
        self.assertEqual(self.editor.recover()[receipt.transaction_id], "committed")

    def test_separate_processes_do_not_overwrite(self):
        # Simulates two agents in independent OS processes with the same snapshot.
        proposals = (self.proposal("one"), self.proposal("two"))
        context = multiprocessing.get_context("spawn")
        queue = context.Queue()
        processes = [
            context.Process(target=_worker, args=(str(self.root), p, queue)) for p in proposals
        ]
        for process in processes:
            process.start()
        for process in processes:
            process.join(timeout=10)
            self.assertEqual(process.exitcode, 0)
        statuses = sorted(queue.get(timeout=3)[0] for _ in processes)
        self.assertEqual(statuses, ["committed", "conflict"])

    def test_parallel_agents_do_not_overwrite(self):
        # independent processes can propose a stale version before lock; at most one wins
        one, two = self.proposal("one"), self.proposal("two")
        # For predictable simultaneous starts, both proposals are prepared before apply.
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(self.editor.apply, p, authorize=lambda _: True) for p in (one, two)
            ]
            successful = [future for future in futures if future.exception() is None]
            conflicts = [
                future for future in futures if isinstance(future.exception(), EditConflict)
            ]
        self.assertEqual(len(successful), 1)
        self.assertEqual(len(conflicts), 1)


if __name__ == "__main__":
    unittest.main()


def test_transazione_scelta_prima_valida_e_mai_riusata(tmp_path):
    """Revisione PR 98: l'id deciso da chi chiama si salva prima della scrittura."""
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")
    editor = NativeEditor(tmp_path)
    proposta = editor.propose_replace(
        work_order_id="wo", agent_id="ag", path="a.py", search="a = 1", replace="a = 2"
    )
    try:
        editor.apply(proposta, authorize=lambda _p: True, transaction_id="../x")
    except NativeEditError:
        pass
    else:
        raise AssertionError("id di transazione non valido accettato")
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "a = 1\n"
    ricevuta = editor.apply(proposta, authorize=lambda _p: True, transaction_id="a" * 32)
    assert ricevuta.transaction_id == "a" * 32
    assert (tmp_path / STATE_DIR / ("a" * 32 + ".json")).is_file()
    nuova = editor.propose_replace(
        work_order_id="wo", agent_id="ag", path="a.py", search="a = 2", replace="a = 3"
    )
    try:
        editor.apply(nuova, authorize=lambda _p: True, transaction_id="a" * 32)
    except NativeEditError:
        pass
    else:
        raise AssertionError("id di transazione riusato")
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "a = 2\n"
