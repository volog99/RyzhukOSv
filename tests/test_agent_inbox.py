import sqlite3
import threading

import pytest

from ryzhuk_os.agent_inbox import AgentInbox
from ryzhuk_os.agent_message_bus import AgentMessage, AgentMessageBus, MessageBusError
from ryzhuk_os.contract_store import ContractRepository


def setup():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    r = ContractRepository(db, threading.RLock())
    return r, AgentMessageBus(r)


def msg(recipient="coder"):
    return AgentMessage(
        type="task_assignment",
        sender="director",
        recipient=recipient,
        summary="implement task",
        project_id="p1",
        task_id="t1",
    )


def test_inbox_is_scoped_to_agent():
    _, b = setup()
    b.publish(msg("coder"))
    b.publish(msg("reviewer"))
    view = AgentInbox(b, "coder").list()
    assert view.total == 1 and view.messages[0].recipient == "coder"


def test_ack_uses_inbox_identity():
    _, b = setup()
    m = msg("coder")
    b.publish(m)
    AgentInbox(b, "coder").acknowledge(m.message_id)
    assert b.status(m.message_id) == "acknowledged"


def test_wrong_agent_cannot_ack():
    _, b = setup()
    m = msg("coder")
    b.publish(m)
    with pytest.raises(MessageBusError):
        AgentInbox(b, "reviewer").acknowledge(m.message_id)


def test_filters_project_and_task():
    _, b = setup()
    b.publish(msg("coder"))
    box = AgentInbox(b, "coder")
    assert box.list(project_id="other").total == 0
    assert box.list(task_id="t1").total == 1
