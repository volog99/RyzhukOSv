from types import SimpleNamespace

from ryzhuk_os.agent_observability import AgentObservability


class Lifecycle:
    def list(self):
        return [
            SimpleNamespace(
                agent_id="a1",
                state=SimpleNamespace(value="BUSY"),
                current_work_order_id="w1",
                role="coder",
                alive=lambda: True,
            ),
            SimpleNamespace(
                agent_id="a2",
                state=SimpleNamespace(value="OFFLINE"),
                current_work_order_id=None,
                role="reviewer",
                alive=lambda: False,
            ),
        ]


def test_agent_observations_and_counts():
    view = AgentObservability(lifecycle=Lifecycle())
    data = view.summary()
    assert data["counts"] == {
        "total": 2,
        "alive": 1,
        "busy": 1,
        "degraded": 0,
        "offline": 1,
        "stopped": 0,
    }
    assert data["agents"][0]["currentWorkOrderId"] == "w1"


def test_existing_audit_is_reused():
    class Ledger:
        def verify(self):
            return {"ok": True, "lines": 3}

    data = AgentObservability(lifecycle=Lifecycle(), ledger=Ledger()).summary()
    assert data["auditIntegrity"]["ok"] is True
