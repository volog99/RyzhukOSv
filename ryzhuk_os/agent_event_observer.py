"""Bridge control-plane AgentEvent objects into the existing observability fabric."""

from __future__ import annotations

from typing import Any

from .contracts.control_plane import AgentEvent, EventType
from .observability_fabric import ObservabilityFabric, TraceEvent

_SECRET_WORDS = {
    "secret",
    "password",
    "passwd",
    "token",
    "api_key",
    "apikey",
    "private_key",
    "credential_value",
}
_SECURITY_EVENTS = {EventType.RESOURCE_DENIED, EventType.REVIEW_REJECTED, EventType.COMMAND_FAILED}


def _safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: "[REDACTED]" if str(k).lower().replace("-", "_") in _SECRET_WORDS else _safe(v)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_safe(v) for v in value]
    return value


def emit_agent_event(fabric: ObservabilityFabric, event: AgentEvent) -> None:
    """Translate once; never persist secret-shaped payload fields."""
    name = event.event_type.value
    prefix = name.split(".", 1)[0]
    kind = {
        "task": "work_order",
        "tool": "tool_call",
        "command": "tool_call",
        "test": "tool_call",
        "agent": "agent",
        "resource": "security",
        "review": "security",
        "correction": "work_order",
        "project": "release",
        "strategy": "agent",
    }.get(prefix, "agent")
    status = (
        "error"
        if event.event_type
        in {
            EventType.COMMAND_FAILED,
            EventType.TEST_FAILED,
            EventType.RESOURCE_DENIED,
            EventType.REVIEW_REJECTED,
        }
        else "ok"
    )
    risk = "high" if event.event_type in _SECURITY_EVENTS else "low"
    metadata = _safe(
        {
            "agentId": event.agent_id,
            "projectId": event.project_id,
            "taskId": event.task_id,
            "eventId": event.event_id,
            "eventType": name,
            "payload": event.payload,
        }
    )
    fabric.emit(
        TraceEvent(
            kind=kind,
            correlation_id=event.correlation_id,
            component="agent-runtime",
            action=name,
            status=status,
            risk_level=risk,
            metadata=metadata,
        )
    )


__all__ = ["emit_agent_event"]
