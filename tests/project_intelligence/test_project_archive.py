"""PG2: archivio dei progetti nello Store e servizio persistente (spec Progetti, sez. 2.2-2.4).

Criterio 1: dopo un riavvio l'elenco dei progetti e' identico (Store su database temporaneo).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ryzhuk_os.contracts.project_card import ProjectCard
from ryzhuk_os.project_intelligence.contracts import ProjectIntelligenceError
from ryzhuk_os.project_intelligence.service import ProjectIntelligenceService
from ryzhuk_os.store import Store


def _card(root: Path, project_id: str = "shop-1", **extra) -> ProjectCard:
    return ProjectCard(project_id=project_id, name="shop", origin="local", root=str(root), **extra)


def test_store_keeps_projects_after_restart(tmp_path: Path):
    db = tmp_path / "hub.sqlite3"
    store = Store(db)
    store.project_archive.save(_card(tmp_path / "a", "a-1"))
    store.project_archive.save(_card(tmp_path / "b", "b-1", work_branch="ryzhuk/fix"))
    before = store.projects()
    store.close()

    again = Store(db)
    assert again.projects() == before
    assert [p["projectId"] for p in before] == ["a-1", "b-1"]
    assert again.project_archive.get("b-1").work_branch == "ryzhuk/fix"
    again.close()


def test_archive_hides_project_but_keeps_row(tmp_path: Path):
    store = Store(tmp_path / "hub.sqlite3")
    store.project_archive.save(_card(tmp_path, "x-1"))
    assert store.project_archive.archive("x-1") is True
    assert store.projects() == []
    assert store.projects(include_archived=True)[0]["archived"] is True
    assert store.project_archive.archive("nessuno") is False
    store.close()


def test_saved_card_is_validated(tmp_path: Path):
    store = Store(tmp_path / "hub.sqlite3")
    with pytest.raises(TypeError):
        store.project_archive.save({"projectId": "x", "root": "/"})  # type: ignore[arg-type]
    store.close()


def test_service_add_folder_is_persistent_and_idempotent(tmp_path: Path):
    folder = tmp_path / "ryzhuk shop"
    folder.mkdir()
    store = Store(tmp_path / "hub.sqlite3")
    service = ProjectIntelligenceService(store=store)
    card = service.add_folder(str(folder))
    assert card["name"] == "ryzhuk shop"
    assert card["origin"] == "local"
    assert card["root"] == str(folder.resolve())
    assert service.add_folder(str(folder))["projectId"] == card["projectId"]
    assert len(service.projects()) == 1

    # Un servizio nuovo (riavvio) ritrova il progetto e lo puo' scansionare.
    revived = ProjectIntelligenceService(store=store)
    assert revived.projects() == service.projects()
    (folder / "a.py").write_text("x = 1")
    assert revived.scan(card["projectId"])["included"] == 1
    store.close()


def test_service_add_folder_refuses_files_and_missing_paths(tmp_path: Path):
    service = ProjectIntelligenceService(store=Store(tmp_path / "hub.sqlite3"))
    (tmp_path / "f.txt").write_text("x")
    for bad in (str(tmp_path / "f.txt"), str(tmp_path / "manca"), ""):
        with pytest.raises(ProjectIntelligenceError):
            service.add_folder(bad)


def test_service_add_folder_refuses_forbidden_roots(tmp_path: Path):
    data = tmp_path / "data"
    (data / "sotto").mkdir(parents=True)
    service = ProjectIntelligenceService(store=Store(tmp_path / "hub.sqlite3"))
    for bad in (str(data), str(data / "sotto"), tmp_path.anchor):
        with pytest.raises(ProjectIntelligenceError):
            service.add_folder(bad, forbidden=(data,))


def test_service_resume_and_archive(tmp_path: Path):
    folder = tmp_path / "p"
    folder.mkdir()
    service = ProjectIntelligenceService(store=Store(tmp_path / "hub.sqlite3"))
    pid = service.add_folder(str(folder))["projectId"]
    resumed = service.resume(pid)
    assert resumed["lastUsedAt"]
    assert resumed["root"] == str(folder.resolve())

    folder.rmdir()
    assert service.projects()[0]["missing"] is True
    with pytest.raises(ProjectIntelligenceError, match="mancante"):
        service.resume(pid)

    assert service.archive(pid)["archived"] is True
    assert service.projects() == []
    with pytest.raises(ProjectIntelligenceError):
        service.resume("sconosciuto")


def test_connect_without_store_still_works(tmp_path: Path):
    service = ProjectIntelligenceService()
    assert service.connect("p", str(tmp_path))["id"] == "p"
    assert service.projects() == []


def test_connect_does_not_write_the_archive(tmp_path: Path):
    # Solo add_folder (con i divieti) scrive l'archivio: connect resta in memoria.
    store = Store(tmp_path / "hub.sqlite3")
    service = ProjectIntelligenceService(store=store)
    service.connect("p", str(tmp_path))
    assert service.projects() == []
    assert service.scan("p")["project"] == "p"
    store.close()


def test_unreadable_row_is_skipped(tmp_path: Path):
    store = Store(tmp_path / "hub.sqlite3")
    store.project_archive.save(_card(tmp_path, "ok-1"))
    with store._lock, store._db:
        store._db.execute("INSERT INTO projects VALUES ('rotto', '{\"projectId\": \"\"}', 0, 1, 1)")
    assert [p["projectId"] for p in store.projects()] == ["ok-1"]
    assert store.project_archive.get("rotto") is None
    store.close()


def test_scan_reports_partial_forbidden_and_missing_folder(tmp_path: Path):
    folder = tmp_path / "p"
    (folder / "data").mkdir(parents=True)
    (folder / "data" / "token.txt").write_text("abc")
    (folder / "a.py").write_text("x = 1")
    store = Store(tmp_path / "hub.sqlite3")
    service = ProjectIntelligenceService(store=store, forbidden=lambda: (folder / "data",))
    pid = service.add_folder(str(folder))["projectId"]
    result = service.scan(pid)
    assert result["partial"] is False
    assert [e["path"] for e in result["entries"]] == ["a.py"]
    with pytest.raises(ProjectIntelligenceError):
        service.add_folder(str(folder / "data"))
    (folder / "a.py").unlink()
    (folder / "data" / "token.txt").unlink()
    (folder / "data").rmdir()
    folder.rmdir()
    with pytest.raises(ProjectIntelligenceError, match="mancante") as caught:
        service.scan(pid)
    assert caught.value.code == "PI_CONFLICT"
    store.close()
