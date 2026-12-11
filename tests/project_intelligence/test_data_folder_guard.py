"""PG2, revisione di PR #99: «Riprendi» non imposta come cartella del progetto una cartella
che contiene i dati di Ryzhuk OS (chat e riquadro dei file la leggerebbero); il progetto
resta in elenco e si scansiona senza entrare in data/. Una radice dentro data/ non si
scansiona (anche se aggiunta con `connect`).
"""

from __future__ import annotations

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


def test_resume_refuses_folder_that_contains_data_but_keeps_it_listed(tmp_path: Path):
    home, service, store = _plancia(tmp_path)
    pid = service.add_folder(str(home))["projectId"]
    with pytest.raises(ProjectIntelligenceError, match="dati di Ryzhuk OS") as caught:
        service.resume(pid)
    assert caught.value.code == "PI_FORBIDDEN"
    assert [p["projectId"] for p in service.projects()] == [pid]
    assert service.projects()[0]["lastUsedAt"] in ("", None)
    assert [e["path"] for e in service.scan(pid)["entries"]] == ["ryzhuk_os/server.py"]
    store.close()


def test_scan_with_root_inside_data_is_refused(tmp_path: Path):
    home, service, store = _plancia(tmp_path)
    service.connect("p", str(home / "data"))
    with pytest.raises(ProjectIntelligenceError) as caught:
        service.scan("p")
    assert caught.value.code == "PI_FORBIDDEN"
    store.close()
