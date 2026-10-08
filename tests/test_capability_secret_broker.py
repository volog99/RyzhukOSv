from __future__ import annotations
import pytest
from agenthub.contracts.control_plane import AgentIdentity, CapabilityAction
from ryzhuk_os.capability_manager import CapabilityDenied, CapabilityManager
from ryzhuk_os.local_vault import LocalAccessVault
from ryzhuk_os.secret_broker import SecretBroker

class FakeGate:
    def __init__(self): self.calls = []
    def check(self, agent, key, detail=""): self.calls.append((agent["id"], key, detail))

def identity(agent_id="agent-1"):
    return AgentIdentity(agent_id=agent_id, role=__import__("agenthub.contracts.control_plane", fromlist=["AgentRole"]).AgentRole.WORKER, project_id="project-1", runtime_id="i-1")

def test_grant_is_task_and_agent_scoped_and_expires():
    now = [1000.0]
    manager = CapabilityManager(FakeGate(), clock=lambda: now[0])
    request = manager.request(agent=identity(), resource_id="credential:github",
        capability="connettori", action=CapabilityAction.USE, task_id="task-1", ttl_seconds=60)
    grant = manager.grant(request, agent={"id": "agent-1"}, ttl_seconds=30)
    assert manager.check(grant.grant_id, agent_id="agent-1", task_id="task-1") == grant
    with pytest.raises(CapabilityDenied): manager.check(grant.id, agent_id="agent-2", task_id="task-1")
    with pytest.raises(CapabilityDenied): manager.check(grant.id, agent_id="agent-1", task_id="task-2")
    now[0] = 1031
    with pytest.raises(CapabilityDenied): manager.check(grant.id, agent_id="agent-1", task_id="task-1")

def test_secret_broker_never_returns_secret_value_as_a_broker_result():
    now = [1000.0]
    manager = CapabilityManager(FakeGate(), clock=lambda: now[0])
    vault = LocalAccessVault()
    vault.put("credential:github", "https://github.com", "TOP-SECRET")
    broker = SecretBroker(vault, manager)
    request = manager.request(agent=identity(), resource_id="credential:github",
        capability="connettori", action=CapabilityAction.USE, task_id="task-1")
    grant = manager.grant(request, agent={"id": "agent-1"})
    handle = broker.issue_handle(grant, credential_id="credential:github",
        origin="https://github.com", field_purpose="authentication", action="github_api",
        agent_id="agent-1", task_id="task-1")
    seen = []
    result = broker.use(handle, agent_id="agent-1", task_id="task-1",
        origin="https://github.com", field_purpose="authentication", action="github_api",
        consumer=lambda secret: seen.append(secret) or {"applied": True})
    assert result == {"applied": True}
    assert seen == ["TOP-SECRET"]
    assert "TOP-SECRET" not in repr(result)
    assert "TOP-SECRET" not in repr(handle)

def test_secret_broker_rejects_wrong_resource():
    manager = CapabilityManager(FakeGate())
    vault = LocalAccessVault()
    vault.put("credential:github", "https://github.com", "TOP-SECRET")
    broker = SecretBroker(vault, manager)
    request = manager.request(agent=identity(), resource_id="credential:other",
        capability="connettori", action=CapabilityAction.USE, task_id="task-1")
    grant = manager.grant(request, agent={"id": "agent-1"})
    with pytest.raises(PermissionError):
        broker.issue_handle(grant, credential_id="credential:github",
            origin="https://github.com", field_purpose="authentication",
            action="github_api", agent_id="agent-1", task_id="task-1")
