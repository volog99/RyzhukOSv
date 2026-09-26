import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.governor_plan import (
    MissionPlan,
    PlanStep,
    advance,
    quality_gate,
    ready_steps,
    validate_plan,
)


def step(step_id, deps=(), acceptance=()):
    return PlanStep(
        id=step_id, objective="fai " + step_id, dependencies=deps, acceptance=acceptance
    )


class TestValidatePlan(unittest.TestCase):
    def test_a_linear_plan_is_valid(self):
        plan = MissionPlan("obiettivo", (step("a"), step("b", ("a",))))
        validate_plan(plan)

    def test_duplicate_ids_are_refused(self):
        with self.assertRaises(ContractValidationError):
            MissionPlan("obiettivo", (step("a"), step("a")))

    def test_an_unknown_dependency_is_refused(self):
        with self.assertRaises(ContractValidationError):
            MissionPlan("obiettivo", (step("a", ("manca",)),))

    def test_a_self_dependency_is_refused(self):
        with self.assertRaises(ContractValidationError):
            MissionPlan("obiettivo", (step("a", ("a",)),))

    def test_a_cycle_is_refused(self):
        with self.assertRaises(ContractValidationError):
            MissionPlan("obiettivo", (step("a", ("b",)), step("b", ("a",))))


class TestQualityGate(unittest.TestCase):
    def test_a_step_without_criteria_passes(self):
        self.assertTrue(quality_gate(step("a"), ()))

    def test_all_criteria_need_evidence(self):
        s = step("a", acceptance=("test verdi", "revisione fatta"))
        self.assertTrue(quality_gate(s, ("test verdi", "revisione fatta")))
        self.assertFalse(quality_gate(s, ("test verdi",)))


class TestReadyAndAdvance(unittest.TestCase):
    def test_ready_steps_are_pending_with_done_dependencies(self):
        plan = MissionPlan("obiettivo", (step("a"), step("b", ("a",))))
        self.assertEqual([s.id for s in ready_steps(plan)], ["a"])
        advanced = advance(plan, "a", "done")
        self.assertEqual([s.id for s in ready_steps(advanced)], ["b"])

    def test_advance_changes_status(self):
        plan = MissionPlan("obiettivo", (step("a"),))
        advanced = advance(plan, "a", "done")
        self.assertEqual(advanced.steps[0].status, "done")

    def test_advance_is_idempotent(self):
        plan = MissionPlan("obiettivo", (step("a"),))
        once = advance(plan, "a", "done")
        twice = advance(once, "a", "done")
        self.assertEqual(once, twice)

    def test_advance_an_unknown_step_raises(self):
        plan = MissionPlan("obiettivo", (step("a"),))
        with self.assertRaises(KeyError):
            advance(plan, "manca", "done")

    def test_advance_an_unknown_status_raises(self):
        plan = MissionPlan("obiettivo", (step("a"),))
        with self.assertRaises(ContractValidationError):
            advance(plan, "a", "sconosciuto")


if __name__ == "__main__":
    unittest.main()
