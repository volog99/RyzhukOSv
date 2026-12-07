from ryzhuk_os.agent_event_observer import emit_agent_event
from ryzhuk_os.contracts.control_plane import AgentEvent, EventType
from ryzhuk_os.observability_fabric import ObservabilityFabric


def test_agent_event_is_projected_to_existing_fabric():
    fabric = ObservabilityFabric()
    emit_agent_event(
        fabric, AgentEvent("e1", EventType.TEST_FAILED, "a1", "p1", "t1", "c1", {"message": "bad"})
    )
    row = fabric.export()[0]
    assert row["kind"] == "tool_call"
    assert row["status"] == "error"
    assert row["correlation_id"] == "c1"


def test_observability_projection_redacts_secret_shaped_fields():
    fabric = ObservabilityFabric()
    emit_agent_event(
        fabric,
        AgentEvent(
            "e2",
            EventType.TOOL_FINISHED,
            "a1",
            "p1",
            "t1",
            "c2",
            {"token": "TOP-SECRET", "nested": {"password": "P"}},
        ),
    )
    row = fabric.export()[0]
    assert "TOP-SECRET" not in str(row)
    assert row["metadata"]["payload"]["token"] == "[REDACTED]"
    assert row["metadata"]["payload"]["nested"]["password"] == "[REDACTED]"
