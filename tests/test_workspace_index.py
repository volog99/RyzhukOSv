from ryzhuk_os.workspace_index import WorkspaceIndex

class Snapshot:
    tasks = ("Fix login bug", "Add tests")
    decisions = ("Use SQLite",)

class Workspace:
    def snapshot(self, *, agent_id, project_id):
        assert agent_id == "agent-a"
        assert project_id == "project-1"
        return Snapshot()

def test_workspace_index_scopes_and_ranks():
    index = WorkspaceIndex(Workspace())
    matches = index.search(agent_id="agent-a", project_id="project-1", query="login")
    assert matches
    assert matches[0].ref == "workspace://project-1/tasks"
    assert "Fix login bug" in matches[0].text
