import unittest

from ryzhuk_os.work_order_execution_bridge import WorkOrderExecutionBridge


class Adapter:
    def execute(self, request):
        return {"completed": True}


class WorkOrderBridgeTests(unittest.TestCase):
    def test_work_order_enters_governed_loop(self):
        class Orders:
            def __init__(self):
                self.state = "assigned"

            def get(self, _):
                return type(
                    "O",
                    (),
                    {
                        "id": "wo_1",
                        "assigned_agent": "a1",
                        "objective": "do it",
                        "budget_usd": 1,
                        "acceptance_criteria": ("done",),
                    },
                )()

            def start(self, _):
                self.state = "in_progress"

            def complete(self, _):
                self.state = "completed"

            def fail(self, _):
                self.state = "failed"

            def block(self, _):
                self.state = "blocked"

        from ryzhuk_os.agent_execution import AgentExecutionLoop
        from ryzhuk_os.execution_plane import ExecutionPlane

        orders = Orders()
        loop = AgentExecutionLoop(ExecutionPlane())
        bridge = WorkOrderExecutionBridge(orders, loop)
        cycle = bridge.execute("wo_1", Adapter())
        self.assertEqual(cycle.status, "succeeded")
        self.assertEqual(orders.state, "completed")


if __name__ == "__main__":
    unittest.main()
