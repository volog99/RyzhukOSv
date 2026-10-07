from ryzhuk_os.agent_memory import MEMORY_EVENT, AgentMemory


class Repo:
    def __init__(self):
        self.items = []

    def append_event(self, event):
        self.items.append(event)

    def events(self):
        return list(self.items)


def test_memory_is_project_and_agent_scoped():
    repo = Repo()
    memory = AgentMemory(repo)
    memory.remember(agent_id="a", project_id="p", text="Use SQLite for local state")
    memory.remember(agent_id="b", project_id="p", text="Use PostgreSQL")
    memory.remember(agent_id="a", project_id="other", text="SQLite")
    found = memory.search(agent_id="a", project_id="p", query="SQLite")
    assert len(found) == 1
    assert found[0].text == "Use SQLite for local state"
    assert repo.items[0].event_type == MEMORY_EVENT
