"""Il ciclo di vita dogfooding (§19) salvato come contratto versionato."""

import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.dogfood import DogfoodChangeRecord
from ryzhuk_os.store import Store


class TestDogfoodStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "hub.sqlite3"
        self.store = Store(self.path)
        self.dogfood = self.store.dogfood

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _change(self, branch="feat/nuova-home"):
        return self.dogfood.create(
            change_id="df1",
            project="ryzhukai",
            branch=branch,
            description="sostituire l'hero della home",
            author="anna",
        )

    def test_a_change_starts_proposed_on_its_own_branch(self):
        record = self._change()
        self.assertEqual(record.stage, "proposed")
        self.assertEqual(record.branch, "feat/nuova-home")
        self.assertEqual(record.revision, 1)

    def test_a_protected_branch_is_refused(self):
        for branch in ("main", "master", "production"):
            with self.subTest(branch=branch):
                with self.assertRaises(ContractValidationError):
                    self._change(branch)

    def test_the_same_id_is_not_created_twice(self):
        self._change()
        with self.assertRaises(ContractValidationError):
            self._change()

    def test_the_whole_cycle_leads_to_approved(self):
        self._change()
        self.assertEqual(self.dogfood.step("df1", "branch").stage, "branched")
        self.assertEqual(
            self.dogfood.step("df1", "reviewer", reviewer="bruno").stage, "branched"
        )
        self.assertEqual(
            self.dogfood.step("df1", "review", reviewer="bruno", approved=True).stage,
            "reviewed",
        )
        self.assertEqual(self.dogfood.step("df1", "stage").stage, "staged")
        measured = self.dogfood.step(
            "df1", "metrics", baseline={"p95": 2.0}, variant={"p95": 1.5}
        )
        self.assertEqual(measured.stage, "measured")
        self.assertEqual(measured.baseline_metrics, {"p95": 2.0})
        final = self.dogfood.step("df1", "approve", approver="carla")
        self.assertEqual(final.stage, "approved")
        self.assertEqual(final.revision, 7)

    def test_a_reviewer_cannot_be_the_author(self):
        self._change()
        self.dogfood.step("df1", "branch")
        with self.assertRaises(ContractValidationError):
            self.dogfood.step("df1", "reviewer", reviewer="anna")

    def test_only_the_assigned_reviewer_decides(self):
        self._change()
        self.dogfood.step("df1", "branch")
        self.dogfood.step("df1", "reviewer", reviewer="bruno")
        with self.assertRaises(ContractValidationError):
            self.dogfood.step("df1", "review", reviewer="carla", approved=True)

    def test_a_rejection_needs_a_reason(self):
        self._change()
        self.dogfood.step("df1", "branch")
        self.dogfood.step("df1", "reviewer", reviewer="bruno")
        with self.assertRaises(ContractValidationError):
            self.dogfood.step("df1", "review", reviewer="bruno", approved=False)
        rejected = self.dogfood.step(
            "df1", "review", reviewer="bruno", approved=False, note="rompe il layout"
        )
        self.assertEqual(rejected.stage, "rejected")

    def test_steps_out_of_order_are_refused(self):
        self._change()
        with self.assertRaises(ContractValidationError):
            self.dogfood.step("df1", "stage")

    def test_an_unknown_step_is_refused(self):
        self._change()
        with self.assertRaises(ContractValidationError):
            self.dogfood.step("df1", "teletrasporto")

    def test_the_change_survives_a_restart_as_a_contract(self):
        self._change()
        self.dogfood.step("df1", "branch")
        self.store.close()
        riaperto = Store(self.path)
        try:
            saved = riaperto.contracts.get("dogfood-change", "df1")
            self.assertIsInstance(saved, DogfoodChangeRecord)
            self.assertEqual(saved.stage, "branched")
            self.assertEqual(riaperto.dogfood.status("df1")["nextSteps"], ["reviewer"])
        finally:
            riaperto.close()

    def test_the_status_says_what_comes_next(self):
        self._change()
        self.assertEqual(self.dogfood.status("df1")["nextSteps"], ["branch"])
        self.dogfood.step("df1", "branch")
        self.assertEqual(self.dogfood.status("df1")["nextSteps"], ["reviewer"])

    def test_an_unknown_change_is_refused(self):
        with self.assertRaises(ContractValidationError):
            self.dogfood.status("non-esiste")
