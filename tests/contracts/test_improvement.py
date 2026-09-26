import unittest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.improvement import (
    AutonomyClass,
    ExperimentRecord,
    ImprovementProposal,
)


class TestImprovementContracts(unittest.TestCase):
    def test_proposal_round_trip_keeps_autonomy_and_rollback(self):
        proposal = ImprovementProposal(
            id="prop-1",
            project_id="project-1",
            trigger="drift detected",
            diagnosis="latency p95 grew",
            baseline="baseline@2026-09-22",
            objective="reduce p95 under 200ms",
            proposed_solution="add cache layer",
            autonomy_class=AutonomyClass.CONTROLLED_CHANGE,
            alternatives=("no-op",),
            affected_components=("router",),
            cost_estimate="2h",
            risk="low",
            experiments=("exp-1",),
            success_thresholds=("p95<200ms",),
            evidence=("test-result",),
            approvals=("release-authority",),
            canary_plan="10% traffic",
            rollback_plan="revert commit",
        )
        self.assertEqual(decode_contract(encode_contract(proposal)), proposal)

    def test_experiment_record_round_trip(self):
        record = ExperimentRecord(
            id="exp-1",
            project_id="project-1",
            proposal_id="prop-1",
            baseline="baseline@1",
            variant="variant@2",
            environment="sandbox",
            decision="promote",
            models=("gpt-6-astra",),
            tools=("run_test",),
            metrics={"p95Ms": "190"},
            verifier="independent-verifier",
        )
        self.assertEqual(decode_contract(encode_contract(record)), record)

    def test_empty_trigger_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "trigger"):
            ImprovementProposal(
                id="prop-2",
                project_id="project-1",
                trigger=" ",
                diagnosis="d",
                baseline="b",
                objective="o",
                proposed_solution="s",
                autonomy_class=AutonomyClass.OBSERVATION,
            )
