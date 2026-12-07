import unittest
from decimal import Decimal

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.work_order import (
    Budget,
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
    WorkOrderStatus,
)


def order() -> WorkOrder:
    return WorkOrder(
        id="wo-001",
        project_id="project-001",
        requesting_office=Office.DIRECTION,
        owning_office=Office.WEB,
        responsible_role="Backend & Systems Engineer",
        objective="Definire il contratto",
        inputs={"source": "mission"},
        constraints=("offline",),
        assumptions=("SQLite disponibile",),
        acceptance_criteria=("round-trip senza perdita",),
        required_evidence=("contract-test",),
        risk_level=RiskLevel.LOW,
        data_classification=DataClassification.INTERNAL,
        allowed_capabilities=("read_repository",),
        forbidden_capabilities=("production_deploy",),
        budget=Budget(max_usd=Decimal("1.50"), max_tokens=20_000),
    )


class TestWorkOrder(unittest.TestCase):
    def test_round_trip_preserves_every_field(self):
        original = order()
        restored = decode_contract(encode_contract(original))
        self.assertEqual(restored, original)
        self.assertEqual(restored.status, WorkOrderStatus.DRAFT)

    def test_empty_objective_is_rejected(self):
        values = order().to_dict()
        values["objective"] = " "
        with self.assertRaisesRegex(ContractValidationError, "objective"):
            WorkOrder.from_dict(values)

    def test_negative_budget_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "max_usd"):
            Budget(max_usd=Decimal("-0.01"))


class TestWorkOrderContractIsReachable(unittest.TestCase):
    """Il contratto `work-order` deve restare leggibile quando l'app parte.

    Regressione: `ryzhuk_os/work_orders.py` importava un modulo inesistente
    (`ryzhuk_os.codec`), quindi `ryzhuk_os.server` non era importabile; e una
    volta importabile registrava un secondo `work-order` al posto di questo.
    """

    def test_importing_the_app_keeps_the_canonical_work_order_decodable(self):
        import ryzhuk_os.server  # noqa: F401 - l'import dell'app e' il requisito

        restored = decode_contract(encode_contract(order()))
        self.assertIs(type(restored), WorkOrder)
