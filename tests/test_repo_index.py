from pathlib import Path

from ryzhuk_os.repo_index import RepoIndex


def test_build_and_search(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "agent.py").write_text(
        "class Agent:\n    pass\n", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text("# demo\n", encoding="utf-8")

    index = RepoIndex(tmp_path)
    assert index.build() == 2
    assert index.files()[0].path == "README.md"

    matches = index.search("Agent class")
    assert matches
    assert matches[0].path == "src/agent.py"
    assert matches[0].line == 1


def test_ignored_directories(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "secret.txt").write_text("secret", encoding="utf-8")
    (tmp_path / "ok.txt").write_text("visible", encoding="utf-8")

    index = RepoIndex(tmp_path)
    assert index.build() == 1
    assert index.read(".git/secret.txt") is None
