import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.experiments import (
    ExperimentStatus,
    measure,
    new_experiment,
    promote,
    rollback,
)


class TestExperiments(unittest.TestCase):
    def test_an_experiment_starts_in_sandbox(self):
        exp = new_experiment("e1", "se cambio il prompt rispondo meglio")
        self.assertEqual(exp.status, ExperimentStatus.SANDBOX)

    def test_measure_records_baseline_and_variant(self):
        exp = new_experiment("e1", "ipotesi")
        measured = measure(exp, {"latenza": 100}, {"latenza": 80})
        self.assertEqual(measured.status, ExperimentStatus.MEASURED)
        self.assertEqual(measured.baseline_metrics["latenza"], 100)
        self.assertEqual(measured.variant_metrics["latenza"], 80)

    def test_an_unmeasured_experiment_cannot_be_measured_twice(self):
        exp = new_experiment("e1", "ipotesi")
        measured = measure(exp, {}, {})
        with self.assertRaises(ContractValidationError):
            measure(measured, {}, {})

    def test_only_the_owner_can_promote(self):
        exp = measure(new_experiment("e1", "ipotesi"), {}, {})
        with self.assertRaises(ContractValidationError):
            promote(exp, "staff", is_owner=False)

    def test_the_owner_promotion_is_recorded(self):
        exp = measure(new_experiment("e1", "ipotesi"), {}, {})
        promoted = promote(exp, "admin", is_owner=True)
        self.assertEqual(promoted.status, ExperimentStatus.PROMOTED)
        self.assertEqual(promoted.promoter, "admin")

    def test_a_sandbox_experiment_cannot_be_promoted(self):
        exp = new_experiment("e1", "ipotesi")
        with self.assertRaises(ContractValidationError):
            promote(exp, "admin", is_owner=True)

    def test_rollback_undoes_a_promotion(self):
        exp = measure(new_experiment("e1", "ipotesi"), {}, {})
        promoted = promote(exp, "admin", is_owner=True)
        rolled_back = rollback(promoted)
        self.assertEqual(rolled_back.status, ExperimentStatus.ROLLED_BACK)

    def test_an_unpromoted_experiment_cannot_be_rolled_back(self):
        exp = measure(new_experiment("e1", "ipotesi"), {}, {})
        with self.assertRaises(ContractValidationError):
            rollback(exp)


if __name__ == "__main__":
    unittest.main()
