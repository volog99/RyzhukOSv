from pathlib import Path

from ryzhuk_os.gate import Gate
from ryzhuk_os.store import Store
from ryzhuk_os.store_secret_broker import StoreSecretBroker as SecretBroker


def agent():
    return {"id": "agent-1", "name": "worker", "provider": "test", "model": "fake"}


def test_handle_is_scoped_and_single_use(tmp_path: Path):
    store = Store(tmp_path / "hub.sqlite3")
    store.add_credential("test", "ci-token", "TOP-SECRET")
    a = agent()
    a["params"] = {"permessi": {"connettori": "on"}}
    broker = SecretBroker(store, Gate(store, lambda _: None))
    lease = broker.issue(
        agent=a,
        credential_id=store.credentials()[0]["id"],
        task_id="task-1",
        project_id="project-1",
    )
    assert "TOP-SECRET" not in lease.handle
    try:
        broker.redeem(lease.handle, agent_id=a["id"], task_id="other", project_id="project-1")
        assert False
    except PermissionError:
        pass
    assert (
        broker.redeem(lease.handle, agent_id=a["id"], task_id="task-1", project_id="project-1")
        == "TOP-SECRET"
    )
    try:
        broker.redeem(lease.handle, agent_id=a["id"], task_id="task-1", project_id="project-1")
        assert False
    except PermissionError:
        pass


def test_broker_cannot_bypass_gate(tmp_path: Path):
    store = Store(tmp_path / "hub.sqlite3")
    store.add_credential("test", "ci-token", "TOP-SECRET")
    a = agent()
    a["params"] = {"permessi": {"connettori": "off"}}
    broker = SecretBroker(store, Gate(store, lambda _: None))
    try:
        broker.issue(
            agent=a,
            credential_id=store.credentials()[0]["id"],
            task_id="task-1",
            project_id="project-1",
        )
        assert False
    except Exception as exc:
        assert exc.__class__.__name__ == "Denied"
