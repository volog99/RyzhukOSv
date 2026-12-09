import unittest
from decimal import Decimal

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.improvement import AutonomyClass, ImprovementProposal
from ryzhuk_os.contracts.work_order import Budget, Office, RiskLevel
from ryzhuk_os.governor import (
    CYCLE,
    Governor,
    ImprovementStage,
    advance,
    assert_distinct_roles,
    can_rollback,
    requires_human_approval,
    requires_independent_review,
    risk_for,
    within_budget,
)


class _FakeRepository:
    def __init__(self):
        self.saved = []

    def save(self, contract):
        self.saved.append(contract)
        return len(self.saved)


class TestGovernorCycle(unittest.TestCase):
    def test_the_cycle_advances_in_order(self):
        stage = CYCLE[0]
        for expected in CYCLE[1:]:
            stage = advance(stage)
            self.assertEqual(stage, expected)

    def test_a_closed_cycle_does_not_advance(self):
        with self.assertRaises(ContractValidationError):
            advance(ImprovementStage.CONFIRMED)
        with self.assertRaises(ContractValidationError):
            advance(ImprovementStage.ROLLED_BACK)

    def test_rollback_only_from_canary_or_observed(self):
        self.assertTrue(can_rollback(ImprovementStage.CANARY))
        self.assertTrue(can_rollback(ImprovementStage.OBSERVED))
        self.assertFalse(can_rollback(ImprovementStage.PROMOTED))
        self.assertFalse(can_rollback(ImprovementStage.DETECTED))


class TestGovernorPolicy(unittest.TestCase):
    def test_g3_and_g4_require_human_approval(self):
        self.assertFalse(requires_human_approval(AutonomyClass.OBSERVATION))
        self.assertFalse(requires_human_approval(AutonomyClass.SAFE_OPTIMIZATION))
        self.assertFalse(requires_human_approval(AutonomyClass.REVERSIBLE_EXPERIMENT))
        self.assertTrue(requires_human_approval(AutonomyClass.CONTROLLED_CHANGE))
        self.assertTrue(requires_human_approval(AutonomyClass.CRITICAL_ACTION))

    def test_independent_review_from_g2_up(self):
        self.assertFalse(requires_independent_review(AutonomyClass.OBSERVATION))
        self.assertFalse(requires_independent_review(AutonomyClass.SAFE_OPTIMIZATION))
        self.assertTrue(requires_independent_review(AutonomyClass.REVERSIBLE_EXPERIMENT))
        self.assertTrue(requires_independent_review(AutonomyClass.CRITICAL_ACTION))

    def test_author_and_verifier_must_differ(self):
        assert_distinct_roles("author-a", "verifier-b")
        with self.assertRaises(ContractValidationError):
            assert_distinct_roles("same", "same")
        with self.assertRaises(ContractValidationError):
            assert_distinct_roles("", "verifier-b")

    def test_budget_guard(self):
        budget = Budget(max_usd=Decimal("1.00"), max_tokens=1000, max_tool_calls=5)
        self.assertTrue(
            within_budget(budget, spent_usd=Decimal("0.50"), tokens_used=500, tool_calls=2)
        )
        self.assertFalse(within_budget(budget, spent_usd=Decimal("1.01")))
        self.assertFalse(within_budget(budget, tokens_used=1001))
        self.assertFalse(within_budget(budget, tool_calls=6))
        self.assertTrue(within_budget(Budget(), spent_usd=Decimal("999")))


class TestGovernorDecisions(unittest.TestCase):
    def proposal(self, autonomy_class):
        return ImprovementProposal(
            id="prop-1",
            project_id="project-1",
            trigger="drift",
            diagnosis="latency grew",
            baseline="baseline@1",
            objective="reduce p95",
            proposed_solution="add cache",
            autonomy_class=autonomy_class,
        )

    def test_safe_class_is_auto_authorized_and_saved(self):
        repository = _FakeRepository()
        decision = Governor(repository).propose(self.proposal(AutonomyClass.SAFE_OPTIMIZATION))
        self.assertTrue(decision.auto_authorized)
        self.assertEqual(decision.required_approvals, ())
        self.assertEqual(decision.stage, ImprovementStage.PROPOSED)
        self.assertEqual(len(repository.saved), 1)

    def test_critical_class_requires_human_approval(self):
        repository = _FakeRepository()
        decision = Governor(repository).propose(self.proposal(AutonomyClass.CRITICAL_ACTION))
        self.assertFalse(decision.auto_authorized)
        self.assertEqual(decision.required_approvals, ("human-approval",))
        self.assertIn("requires approval", decision.reason)
        self.assertIn("g4", decision.reason)

    def test_plan_defaults_to_direction(self):
        # S03: gli ordini nuovi nascono in DIRECTION (Uffici -> Squadre).
        order = Governor(_FakeRepository()).plan(self.proposal(AutonomyClass.REVERSIBLE_EXPERIMENT))
        self.assertEqual(order.owning_office, Office.DIRECTION)
        self.assertEqual(order.responsible_role, "Portfolio Director")

    def test_plan_generates_a_work_order_for_the_office(self):
        order = Governor(_FakeRepository()).plan(
            self.proposal(AutonomyClass.REVERSIBLE_EXPERIMENT), owning_office=Office.WEB
        )
        self.assertEqual(order.id, "wo-prop-1")
        self.assertEqual(order.owning_office, Office.WEB)
        self.assertEqual(order.requesting_office, Office.DIRECTION)
        self.assertEqual(order.responsible_role, "Web Office Lead")
        self.assertEqual(order.inputs["proposedBy"], "Improvement Architect")
        self.assertEqual(order.dependencies, ("prop-1",))
        self.assertEqual(order.risk_level, RiskLevel.MEDIUM)
        self.assertEqual(order.inputs["proposalId"], "prop-1")
        self.assertEqual(order.inputs["autonomyClass"], "g2")
        self.assertTrue(order.acceptance_criteria)
        self.assertTrue(order.required_evidence)

    def test_risk_follows_autonomy_class(self):
        self.assertEqual(risk_for(AutonomyClass.OBSERVATION), RiskLevel.LOW)
        self.assertEqual(risk_for(AutonomyClass.SAFE_OPTIMIZATION), RiskLevel.LOW)
        self.assertEqual(risk_for(AutonomyClass.REVERSIBLE_EXPERIMENT), RiskLevel.MEDIUM)
        self.assertEqual(risk_for(AutonomyClass.CONTROLLED_CHANGE), RiskLevel.HIGH)
        self.assertEqual(risk_for(AutonomyClass.CRITICAL_ACTION), RiskLevel.CRITICAL)

    def test_a_repeated_objective_is_refused(self):
        class _Repository:
            def __init__(self):
                self.saved = []

            def save(self, contract):
                self.saved.append(contract)
                return len(self.saved)

            def list(self, contract_type):
                return self.saved

        repository = _Repository()
        governor = Governor(repository)
        governor.propose(self.proposal(AutonomyClass.SAFE_OPTIMIZATION))
        repeated = ImprovementProposal(
            id="prop-2",
            project_id="project-1",
            trigger="drift",
            diagnosis="latency grew again",
            baseline="baseline@1",
            objective="reduce p95",
            proposed_solution="add cache",
            autonomy_class=AutonomyClass.SAFE_OPTIMIZATION,
        )
        with self.assertRaises(ContractValidationError):
            governor.propose(repeated)
