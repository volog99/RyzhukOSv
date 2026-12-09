import unittest
from dataclasses import replace

from ryzhuk_os.collaboration import (
    accept_handoff,
    blocked_orders,
    can_release,
    complete_handoff,
    correlation_chain,
    cross_office_order,
    dependencies_ready,
    propose_handoff,
    ready_orders,
    reject_handoff,
    release_blockers,
    unsatisfied_dependencies,
    with_dependency_status,
)
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.handoff import HandoffStatus
from ryzhuk_os.contracts.work_order import Office, WorkOrderStatus
from ryzhuk_os.intake import intake_from_request


def make_order(
    order_id="wo-1",
    office=Office.WEB,
    responsible="Frontend/UI Engineer",
    risk="low",
    dependencies=(),
    correlation="corr-1",
    status=None,
):
    intake = intake_from_request(
        {"id": order_id, "objective": "Publish the checkout page", "riskLevel": risk},
        project_id="project-1",
    )
    order = replace(
        intake.work_order,
        owning_office=office,
        responsible_role=responsible,
        dependencies=tuple(dependencies),
        correlation_id=correlation,
    )
    if status is not None:
        order = replace(order, status=status)
    return order


class TestDependencies(unittest.TestCase):
    def test_an_order_without_dependencies_is_ready(self):
        order = make_order()
        self.assertEqual(unsatisfied_dependencies(order, ()), ())
        self.assertTrue(dependencies_ready(order, ()))

    def test_an_open_dependency_blocks_the_order(self):
        order = make_order(dependencies=("wo-design",))
        self.assertEqual(unsatisfied_dependencies(order, ()), ("wo-design",))
        self.assertFalse(dependencies_ready(order, ()))
        self.assertTrue(dependencies_ready(order, {"wo-design"}))

    def test_ready_and_blocked_split_the_board(self):
        first = make_order(order_id="wo-1")
        second = make_order(order_id="wo-2", dependencies=("wo-1",))
        self.assertEqual(ready_orders((first, second), ()), (first,))
        self.assertEqual(blocked_orders((first, second), ()), (second,))
        self.assertEqual(ready_orders((first, second), {"wo-1"}), (first, second))

    def test_an_unsatisfied_dependency_moves_the_order_to_waiting_dependency(self):
        order = make_order(status=WorkOrderStatus.PLANNED, dependencies=("wo-design",))
        blocked = with_dependency_status(order, ())
        self.assertEqual(blocked.status, WorkOrderStatus.WAITING_DEPENDENCY)
        self.assertEqual(blocked.revision, order.revision + 1)

    def test_a_satisfied_dependency_brings_the_order_back_to_planned(self):
        order = make_order(status=WorkOrderStatus.WAITING_DEPENDENCY, dependencies=("wo-design",))
        released = with_dependency_status(order, {"wo-design"})
        self.assertEqual(released.status, WorkOrderStatus.PLANNED)
        self.assertEqual(released.revision, order.revision + 1)

    def test_a_stable_order_is_returned_untouched(self):
        order = make_order(dependencies=("wo-design",), status=WorkOrderStatus.WAITING_DEPENDENCY)
        self.assertIs(with_dependency_status(order, ()), order)


class TestCrossOfficeTasks(unittest.TestCase):
    def test_a_cross_office_task_keeps_the_chain_and_depends_on_the_origin(self):
        origin = make_order(
            order_id="wo-design", office=Office.DESIGN, responsible="Product Designer"
        )
        derived = cross_office_order(
            origin,
            new_id="wo-web",
            owning_office=Office.WEB,
            responsible_role="Frontend/UI Engineer",
            objective="Implement the approved interface",
        )
        self.assertEqual(derived.id, "wo-web")
        self.assertEqual(derived.owning_office, Office.WEB)
        self.assertEqual(derived.requesting_office, Office.DESIGN)
        self.assertEqual(derived.dependencies, ("wo-design",))
        self.assertEqual(derived.correlation_id, origin.correlation_id)
        self.assertEqual(derived.status, WorkOrderStatus.DRAFT)
        self.assertEqual(derived.attempt, 0)
        self.assertEqual(derived.created_at, derived.updated_at)

    def test_a_cross_office_task_needs_another_office(self):
        origin = make_order()
        with self.assertRaisesRegex(ContractValidationError, "different office"):
            cross_office_order(
                origin,
                new_id="wo-web-2",
                owning_office=Office.WEB,
                responsible_role="Frontend/UI Engineer",
                objective="Same office",
            )

    def test_a_cross_office_task_needs_a_new_identifier(self):
        origin = make_order()
        with self.assertRaisesRegex(ContractValidationError, "new identifier"):
            cross_office_order(
                origin,
                new_id=origin.id,
                owning_office=Office.DESIGN,
                responsible_role="Product Designer",
                objective="Reuse the identifier",
            )

    def test_a_cross_office_task_needs_a_role_of_that_office(self):
        origin = make_order()
        with self.assertRaisesRegex(ContractValidationError, "unknown role"):
            cross_office_order(
                origin,
                new_id="wo-design",
                owning_office=Office.DESIGN,
                responsible_role="AppSec Engineer",
                objective="Wrong office role",
            )


class TestHandoffs(unittest.TestCase):
    def setUp(self):
        self.order = make_order(order_id="wo-design", office=Office.DESIGN)

    def propose(self, **overrides):
        options = {
            "handoff_id": "handoff-1",
            "to_office": Office.WEB,
            "to_role": "Frontend/UI Engineer",
            "deliverable": "specifiche di interfaccia",
            "acceptance": "ogni stato documentato",
            "evidence": ("design-spec@1", "contrast-report@1"),
        }
        options.update(overrides)
        return propose_handoff(self.order, **options)

    def test_a_handoff_carries_the_chain_and_the_evidence(self):
        handoff = self.propose()
        self.assertEqual(handoff.project_id, self.order.project_id)
        self.assertEqual(handoff.work_order_id, self.order.id)
        self.assertEqual(handoff.correlation_id, self.order.correlation_id)
        self.assertEqual(handoff.from_office, Office.DESIGN)
        self.assertEqual(handoff.from_role, self.order.responsible_role)
        self.assertEqual(handoff.status, HandoffStatus.PROPOSED)
        self.assertEqual(handoff.revision, 0)

    def test_a_handoff_inside_one_office_changes_role(self):
        # Regola S03: prima due uffici uguali erano rifiutati; ora basta
        # cambiare ruolo o agente (con la sola DIRECTION ogni passaggio sta li').
        order = make_order(
            order_id="wo-dir", office=Office.DIRECTION, responsible="Portfolio Director"
        )
        handoff = propose_handoff(
            order,
            handoff_id="handoff-dir",
            to_office=Office.DIRECTION,
            to_role="Risk Officer",
            deliverable="piano dei rischi",
            acceptance="ogni rischio ha un responsabile",
            evidence=("risk-plan@1",),
        )
        self.assertEqual(handoff.from_office, Office.DIRECTION)
        self.assertEqual(handoff.to_office, Office.DIRECTION)

    def test_a_role_does_not_hand_off_to_itself(self):
        order = make_order(order_id="wo-d", office=Office.DESIGN, responsible="Product Designer")
        with self.assertRaisesRegex(ContractValidationError, "cambiare ruolo o agente"):
            propose_handoff(
                order,
                handoff_id="handoff-same",
                to_office=Office.DESIGN,
                to_role="Product Designer",
                deliverable="specifiche",
                acceptance="complete",
                evidence=("design-spec@1",),
            )

    def test_the_same_role_hands_off_between_two_agents(self):
        order = make_order(order_id="wo-d", office=Office.DESIGN, responsible="Product Designer")
        handoff = propose_handoff(
            order,
            handoff_id="handoff-agents",
            to_office=Office.DESIGN,
            to_role="Product Designer",
            deliverable="specifiche",
            acceptance="complete",
            evidence=("design-spec@1",),
            from_agent="agente-1",
            to_agent="agente-2",
        )
        self.assertEqual((handoff.from_agent, handoff.to_agent), ("agente-1", "agente-2"))

    def _agent_handoff(self, from_agent="agente-1", to_agent="agente-2"):
        order = make_order(order_id="wo-d", office=Office.DESIGN, responsible="Product Designer")
        return propose_handoff(
            order,
            handoff_id="handoff-agents",
            to_office=Office.DESIGN,
            to_role="Product Designer",
            deliverable="specifiche",
            acceptance="complete",
            evidence=("design-spec@1",),
            from_agent=from_agent,
            to_agent=to_agent,
        )

    def test_the_named_receiving_agent_accepts(self):
        accepted = accept_handoff(
            self._agent_handoff(),
            to_role="Product Designer",
            to_agent="agente-2",
            received_evidence=("design-spec@1",),
        )
        self.assertEqual(accepted.status, HandoffStatus.ACCEPTED)

    def test_another_agent_cannot_accept_a_named_handoff(self):
        for receiver in ("agente-3", "", "   "):
            with self.subTest(receiver=receiver):
                with self.assertRaisesRegex(ContractValidationError, "agente-2"):
                    accept_handoff(
                        self._agent_handoff(),
                        to_role="Product Designer",
                        to_agent=receiver,
                        received_evidence=("design-spec@1",),
                    )

    def test_an_agent_cannot_accept_its_own_handoff(self):
        # Cambio di ruolo con lo stesso agente: il passaggio e' valido, ma chi lo
        # propone non puo' anche accettarlo.
        order = make_order(order_id="wo-d", office=Office.DESIGN, responsible="Product Designer")
        handoff = propose_handoff(
            order,
            handoff_id="handoff-own",
            to_office=Office.WEB,
            to_role="Frontend/UI Engineer",
            deliverable="specifiche",
            acceptance="complete",
            evidence=("design-spec@1",),
            from_agent="agente-1",
        )
        with self.assertRaisesRegex(ContractValidationError, "proprio passaggio"):
            accept_handoff(
                handoff,
                to_role="Frontend/UI Engineer",
                to_agent="agente-1",
                received_evidence=("design-spec@1",),
            )

    def test_naming_oneself_as_receiver_does_not_bypass_the_rule(self):
        order = make_order(order_id="wo-d", office=Office.DESIGN, responsible="Product Designer")
        handoff = propose_handoff(
            order,
            handoff_id="handoff-self",
            to_office=Office.WEB,
            to_role="Frontend/UI Engineer",
            deliverable="specifiche",
            acceptance="complete",
            evidence=("design-spec@1",),
            from_agent="agente-1",
            to_agent="agente-1",
        )
        with self.assertRaisesRegex(ContractValidationError, "proprio passaggio"):
            accept_handoff(
                handoff,
                to_role="Frontend/UI Engineer",
                to_agent="agente-1",
                received_evidence=("design-spec@1",),
            )

    def test_the_receiver_must_be_a_role_of_the_receiving_office(self):
        with self.assertRaisesRegex(ContractValidationError, "unknown role"):
            self.propose(to_role="Product Designer")

    def test_an_incomplete_delivery_is_blocked(self):
        with self.assertRaisesRegex(ContractValidationError, "evidence"):
            self.propose(evidence=())

    def test_only_the_expected_role_accepts(self):
        with self.assertRaisesRegex(ContractValidationError, "expected role"):
            accept_handoff(
                self.propose(),
                to_role="Backend & Systems Engineer",
                received_evidence=("design-spec@1", "contrast-report@1"),
            )

    def test_the_receiver_blocks_a_handoff_with_missing_evidence(self):
        with self.assertRaisesRegex(ContractValidationError, "incomplete"):
            accept_handoff(
                self.propose(),
                to_role="Frontend/UI Engineer",
                received_evidence=("design-spec@1",),
            )

    def test_accept_then_complete(self):
        accepted = accept_handoff(
            self.propose(),
            to_role="Frontend/UI Engineer",
            received_evidence=("design-spec@1", "contrast-report@1"),
        )
        self.assertEqual(accepted.status, HandoffStatus.ACCEPTED)
        self.assertEqual(accepted.revision, 1)
        completed = complete_handoff(accepted)
        self.assertEqual(completed.status, HandoffStatus.COMPLETED)
        self.assertEqual(completed.revision, 2)

    def test_a_handoff_can_only_be_accepted_once(self):
        accepted = accept_handoff(
            self.propose(),
            to_role="Frontend/UI Engineer",
            received_evidence=("design-spec@1", "contrast-report@1"),
        )
        with self.assertRaisesRegex(ContractValidationError, "proposed handoff"):
            accept_handoff(
                accepted,
                to_role="Frontend/UI Engineer",
                received_evidence=("design-spec@1", "contrast-report@1"),
            )

    def test_only_an_accepted_handoff_is_completed(self):
        with self.assertRaisesRegex(ContractValidationError, "accepted handoff"):
            complete_handoff(self.propose())

    def test_a_rejection_always_carries_a_reason(self):
        with self.assertRaisesRegex(ContractValidationError, "reason"):
            reject_handoff(self.propose(), "   ")
        rejected = reject_handoff(self.propose(), "contrasto insufficiente")
        self.assertEqual(rejected.status, HandoffStatus.REJECTED)
        self.assertEqual(rejected.note, "contrasto insufficiente")

    def test_a_closed_handoff_is_not_rejected_again(self):
        completed = complete_handoff(
            accept_handoff(
                self.propose(),
                to_role="Frontend/UI Engineer",
                received_evidence=("design-spec@1", "contrast-report@1"),
            )
        )
        with self.assertRaisesRegex(ContractValidationError, "proposed or accepted"):
            reject_handoff(completed, "too late")


class TestReleaseGate(unittest.TestCase):
    def test_a_release_without_review_and_evidence_is_blocked(self):
        order = make_order(status=WorkOrderStatus.RUNNING)
        blockers = release_blockers(order)
        self.assertIn("the order is not in integration review", blockers)
        self.assertIn("independent review is missing", blockers)
        self.assertFalse(can_release(order))

    def test_a_reviewed_order_with_all_evidence_can_be_released(self):
        order = make_order(status=WorkOrderStatus.INTEGRATION_REVIEW)
        order = replace(order, reviews=("independent-code-review@1",))
        self.assertEqual(release_blockers(order, order.required_evidence), ())
        self.assertTrue(can_release(order, order.required_evidence))

    def test_missing_evidence_is_named_in_the_blockers(self):
        order = make_order(status=WorkOrderStatus.INTEGRATION_REVIEW)
        order = replace(order, reviews=("independent-code-review@1",))
        blockers = release_blockers(order, ())
        self.assertEqual(len(blockers), 1)
        self.assertIn("missing evidence", blockers[0])
        self.assertIn(order.required_evidence[0], blockers[0])


class TestCorrelationChain(unittest.TestCase):
    def test_orders_are_grouped_by_correlation_id(self):
        first = make_order(order_id="wo-1", correlation="corr-a")
        second = make_order(order_id="wo-2", correlation="corr-a")
        third = make_order(order_id="wo-3", correlation="corr-b")
        chains = correlation_chain((first, second, third))
        self.assertEqual(set(chains), {"corr-a", "corr-b"})
        self.assertEqual([order.id for order in chains["corr-a"]], ["wo-1", "wo-2"])
        self.assertEqual([order.id for order in chains["corr-b"]], ["wo-3"])

    def test_an_order_without_a_correlation_uses_its_own_identifier(self):
        order = make_order(order_id="wo-9", correlation="")
        self.assertEqual(set(correlation_chain((order,))), {"wo-9"})


if __name__ == "__main__":
    unittest.main()
