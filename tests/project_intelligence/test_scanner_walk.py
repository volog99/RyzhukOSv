"""PG2: lo scanner usa `os.walk` e pota le cartelle escluse prima di entrarci (criterio 3)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ryzhuk_os.project_intelligence.discovery import ProjectScanner


def _repo(root: Path) -> None:
    (root / "src" / "pkg").mkdir(parents=True)
    (root / "src" / "pkg" / "a.py").write_text("x = 1")
    for heavy in (".git/objects/ab", "node_modules/left-pad/lib"):
        (root / heavy).mkdir(parents=True)
        (root / heavy / "f.js").write_text("y = 2")


def test_scanner_does_not_enter_git_or_node_modules(tmp_path: Path):
    _repo(tmp_path)
    scanner = ProjectScanner()
    report = scanner.report(tmp_path)
    entries = report.entries
    visited = {Path(d).relative_to(tmp_path.resolve()).as_posix() for d in report.visited}
    assert visited == {".", "src", "src/pkg"}
    assert [e.path for e in entries if e.status == "included"] == ["src/pkg/a.py"]
    assert report.partial is False


def test_scanner_respects_gitignore_dirs_before_entering(tmp_path: Path):
    _repo(tmp_path)
    (tmp_path / "out" / "deep").mkdir(parents=True)
    (tmp_path / "out" / "deep" / "z.py").write_text("z = 3")
    (tmp_path / ".gitignore").write_text("out/\n")
    scanner = ProjectScanner()
    visited = scanner.report(tmp_path).visited
    assert not any("out" in Path(d).parts for d in visited)


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="senza collegamenti simbolici")
def test_scanner_does_not_follow_dirs_outside_root(tmp_path: Path):
    root, outside = tmp_path / "root", tmp_path / "fuori"
    root.mkdir()
    outside.mkdir()
    (outside / "segreto.py").write_text("s = 1")
    try:
        (root / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("collegamenti simbolici non permessi")
    scanner = ProjectScanner()
    report = scanner.report(root)
    assert all("segreto" not in e.path for e in report.entries if e.status == "included")
    assert all(Path(d).resolve() != outside.resolve() for d in report.visited)


def test_scanner_stops_at_file_limit_and_says_partial(tmp_path: Path):
    for i in range(5):
        (tmp_path / f"f{i}.py").write_text("x = 1")
    scanner = ProjectScanner(max_files=3)
    report = scanner.report(tmp_path)
    assert len(report.entries) == 3
    assert report.partial is True


def test_scanner_stops_at_time_limit(tmp_path: Path, monkeypatch):
    for i in range(3):
        (tmp_path / f"f{i}.py").write_text("x = 1")
    ticks = iter([0.0, 0.0, 500.0, 500.0, 500.0, 500.0])
    monkeypatch.setattr(
        "ryzhuk_os.project_intelligence.discovery.time.monotonic", lambda: next(ticks)
    )
    assert ProjectScanner(max_seconds=120).report(tmp_path).partial is True


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="senza collegamenti simbolici")
def test_scanner_does_not_loop_on_junction_like_dirs(tmp_path: Path, monkeypatch):
    # Una junction su Windows con Python 3.10 non e' un link per os.path.islink: la si
    # simula con un collegamento simbolico e islink finto che dice sempre «no».
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.py").write_text("x = 1")
    try:
        (tmp_path / "a" / "giro").symlink_to(tmp_path / "a", target_is_directory=True)
    except OSError:
        pytest.skip("collegamenti simbolici non permessi")
    monkeypatch.setattr(os.path, "islink", lambda _p: False)
    scanner = ProjectScanner(max_files=50)
    report = scanner.report(tmp_path)
    assert [e.path for e in report.entries] == ["a/x.py"]
    assert report.partial is False


def test_scanner_time_limit_counts_folders_too(tmp_path: Path, monkeypatch):
    for i in range(3):
        (tmp_path / f"d{i}").mkdir()
    ticks = iter([0.0] + [500.0] * 20)
    monkeypatch.setattr(
        "ryzhuk_os.project_intelligence.discovery.time.monotonic", lambda: next(ticks)
    )
    report = ProjectScanner(max_seconds=120).report(tmp_path)
    assert report.partial is True
    assert len(report.visited) == 1


def test_scanner_never_enters_forbidden_dirs_and_skips_sensitive_files(tmp_path: Path):
    # Un progetto che contiene la cartella dei dati di Ryzhuk OS (revisione di PG2).
    data = tmp_path / "ryzhuk" / "data"
    data.mkdir(parents=True)
    (data / "token.txt").write_text("abc")
    (tmp_path / "ryzhuk" / "app.py").write_text("x = 1")
    (tmp_path / "fernet.key").write_text("chiave")
    report = ProjectScanner().report(tmp_path, forbidden=(data,))
    paths = {e.path: e for e in report.entries}
    assert "ryzhuk/data/token.txt" not in paths
    assert all(Path(d).resolve() != data.resolve() for d in report.visited)
    assert paths["fernet.key"].status == "excluded"
    assert paths["ryzhuk/app.py"].status == "included"
