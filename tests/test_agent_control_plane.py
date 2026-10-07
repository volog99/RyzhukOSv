from types import SimpleNamespace

import pytest

from ryzhuk_os.agent_control_plane import AgentControlPlane


class FakeLifecycle:
    def __init__(self):
        self.calls = []
        self.lease = SimpleNamespace(role="code", state=SimpleNamespace(value="READY"))

    def can_accept(self, agent_id):
        self.calls.append(("can_accept", agent_id))
        return True

    def get(self, agent_id):
        return self.lease

    def claim(self, agent_id, work_order_id):
        self.calls.append(("claim", agent_id, work_order_id))

    def release(self, agent_id, work_order_id):
        self.calls.append(("release", agent_id, work_order_id))


class FakeOrders:
    def assign(self, work_order_id, agent_id):
        return {"id": work_order_id, "agent": agent_id, "state": "assigned"}

    def transition(self, work_order_id, state):
        return {"id": work_order_id, "state": state}


class FakeBus:
    def __init__(self):
        self.events = []

    def publish(self, *args, **kwargs):
        self.events.append((args, kwargs))


def test_admission_requires_live_agent():
    lifecycle = FakeLifecycle()
    lifecycle.can_accept = lambda _: False
    plane = AgentControlPlane(
        lifecycle=lifecycle, work_orders=FakeOrders(), bus=FakeBus()
    )
    assert plane.admit("a1").accepted is False


def test_assign_claims_after_work_order_assignment():
    lifecycle = FakeLifecycle()
    plane = AgentControlPlane(
        lifecycle=lifecycle, work_orders=FakeOrders(), bus=FakeBus()
    )
    result = plane.assign("wo1", "a1")
    assert result["state"] == "assigned"
    assert ("claim", "a1", "wo1") in lifecycle.calls


def test_gate_can_deny_capability():
    lifecycle = FakeLifecycle()

    class DenyGate:
        def allows(self, agent, capability):
            return "off"

    plane = AgentControlPlane(
        lifecycle=lifecycle, work_orders=FakeOrders(), bus=FakeBus(), gate=DenyGate()
    )
    with pytest.raises(PermissionError):
        plane.assign("wo1", "a1", capability="codice")


def test_reject_releases_and_notifies():
    lifecycle = FakeLifecycle()
    bus = FakeBus()
    plane = AgentControlPlane(lifecycle=lifecycle, work_orders=FakeOrders(), bus=bus)
    result = plane.reject("wo1", "a1", "blocked")
    assert result["state"] == "failed"
    assert ("release", "a1", "wo1") in lifecycle.calls
    assert bus.events
