"""PG2, revisione di PR #99: una cartella che contiene i dati di Ryzhuk OS (la cartella della
plancia, il progetto predefinito) si riprende e si scansiona senza entrare in data/; una radice
dentro data/ non si riprende e non si scansiona (anche se aggiunta con `connect`). Un
collegamento a file che punta dentro data/ resta fuori dall'inventario.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ryzhuk_os.project_intelligence.contracts import ProjectIntelligenceError
from ryzhuk_os.project_intelligence.service import ProjectIntelligenceService
from ryzhuk_os.store import Store


def _plancia(tmp_path: Path) -> tuple[Path, ProjectIntelligenceService, Store]:
    home = tmp_path / "RyzhukOS"
    (home / "ryzhuk_os").mkdir(parents=True)
    (home / "ryzhuk_os" / "server.py").write_text("x = 1")
    data = home / "data"
    data.mkdir()
    (data / "fernet.key").write_text("chiave-finta")
    store = Store(tmp_path / "db" / "hub.sqlite3")
    return home, ProjectIntelligenceService(store=store, forbidden=lambda: (data,)), store


def test_resume_accepts_folder_that_contains_data_and_scan_skips_data(tmp_path: Path):
    home, service, store = _plancia(tmp_path)
    pid = service.add_folder(str(home))["projectId"]
    assert service.resume(pid)["lastUsedAt"]
    assert [e["path"] for e in service.scan(pid)["entries"]] == ["ryzhuk_os/server.py"]
    store.close()


def test_resume_refuses_root_inside_data(tmp_path: Path):
    home = tmp_path / "RyzhukOS"
    project = home / "data" / "progetto"
    project.mkdir(parents=True)
    blocked: list[Path] = []
    store = Store(tmp_path / "db" / "hub.sqlite3")
    service = ProjectIntelligenceService(store=store, forbidden=lambda: tuple(blocked))
    pid = service.add_folder(str(project))["projectId"]
    blocked.append(home / "data")
    with pytest.raises(ProjectIntelligenceError, match="dati di Ryzhuk OS") as caught:
        service.resume(pid)
    assert caught.value.code == "PI_FORBIDDEN"
    assert service.projects()[0]["lastUsedAt"] in ("", None)
    store.close()


def test_file_link_into_data_is_excluded(tmp_path: Path):
    home, service, store = _plancia(tmp_path)
    (home / "data" / "chat.txt").write_text("ciao")
    try:
        os.symlink(home / "data" / "chat.txt", home / "ryzhuk_os" / "chiave.txt")
    except (OSError, NotImplementedError):
        store.close()
        pytest.skip("il sistema non permette i collegamenti")
    pid = service.add_folder(str(home))["projectId"]
    entries = {e["path"]: e for e in service.scan(pid)["entries"]}
    assert entries["ryzhuk_os/chiave.txt"]["status"] == "excluded"
    assert [p for p, e in entries.items() if e["status"] == "included"] == ["ryzhuk_os/server.py"]
    store.close()


def test_scan_with_root_inside_data_is_refused(tmp_path: Path):
    home, service, store = _plancia(tmp_path)
    service.connect("p", str(home / "data"))
    with pytest.raises(ProjectIntelligenceError) as caught:
        service.scan("p")
    assert caught.value.code == "PI_FORBIDDEN"
    store.close()
