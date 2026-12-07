from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.control_plane import (
    AccessGrant,
    AgentEvent,
    AgentIdentity,
    AgentRole,
    AgentState,
    CapabilityAction,
    CapabilityRequest,
    CorrectionKind,
    CorrectionRequest,
    EventType,
    VerificationOutcome,
    VerificationState,
)


def test_control_plane_contracts_round_trip() -> None:
    identity = AgentIdentity(
        agent_id="agent-1",
        role=AgentRole.WORKER,
        project_id="project-1",
        task_id="task-1",
        state=AgentState.RUNNING,
    )
    event = AgentEvent(
        event_id="event-1",
        event_type=EventType.TASK_STARTED,
        agent_id=identity.agent_id,
        project_id="project-1",
        task_id="task-1",
        correlation_id="corr-1",
        payload={"checkpoint": "cp-1"},
    )
    encoded = encode_contract(event)
    decoded = decode_contract(encoded)
    assert decoded == event


def test_access_grant_is_secretless() -> None:
    grant = AccessGrant(
        grant_id="grant-1",
        request_id="req-1",
        agent_id="agent-1",
        resource_id="production-ssh",
        capability="ssh",
        action=CapabilityAction.EXECUTE,
        expires_at="2099-01-01T00:00:00Z",
    )
    assert grant.secretless is True
    assert grant.to_dict()["secretless"] is True
    assert not {"secret", "password", "token"}.intersection(grant.to_dict())


def test_verification_and_correction_are_machine_to_machine() -> None:
    outcome = VerificationOutcome(
        verification_id="verification-1",
        target_id="artifact-1",
        project_id="project-1",
        verifier_agent_id="verifier-1",
        stage="task",
        state=VerificationState.FAILED,
        findings=("test failure",),
    )
    correction = CorrectionRequest(
        correction_id="correction-1",
        source_id=outcome.target_id,
        project_id="project-1",
        requested_by="verifier-1",
        kind=CorrectionKind.VERIFICATION_FAILURE,
        summary="Fix the failing test",
        evidence_ids=("evidence-1",),
    )
    assert correction.source_id == outcome.target_id


def test_capability_request_carries_reference_not_secret() -> None:
    request = CapabilityRequest(
        request_id="req-1",
        agent_id="agent-1",
        project_id="project-1",
        task_id="task-1",
        capability="ssh",
        action=CapabilityAction.EXECUTE,
        resource_id="production-ssh",
        reason="deploy verified artifact",
        duration_seconds=1800,
    )
    assert request.resource_id == "production-ssh"
    assert "password" not in str(request.to_dict()).lower()
