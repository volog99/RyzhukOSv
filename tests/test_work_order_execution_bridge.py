import sqlite3
import threading
import unittest

from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.work_order_execution_bridge import WorkOrderExecutionBridge
from ryzhuk_os.work_orders import WorkOrderEngine


class Adapter:
    def execute(self, request):
        return {"completed": True}


class WorkOrderBridgeTests(unittest.TestCase):
    def test_work_order_enters_governed_loop(self):
        from ryzhuk_os.agent_execution import AgentExecutionLoop
        from ryzhuk_os.execution_plane import ExecutionPlane

        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        repo = ContractRepository(db, threading.Lock())
        orders = WorkOrderEngine(repo, AgentMessageBus(repo))
        order = orders.create(
            project_id="p",
            title="Task",
            objective="do it",
            budget_usd=1,
            acceptance_criteria=("done",),
            assigned_agent="a1",
        )
        loop = AgentExecutionLoop(ExecutionPlane())
        bridge = WorkOrderExecutionBridge(orders, loop)
        cycle = bridge.execute(order.id, Adapter())
        self.assertEqual(cycle.status, "succeeded")
        self.assertEqual(orders.get(order.id).state, "completed")


if __name__ == "__main__":
    unittest.main()
