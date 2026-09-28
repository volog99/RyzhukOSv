"""Salvataggio dal pannello: il conflitto si vede dall'impronta del contenuto,
anche quando due salvataggi cadono nello stesso millisecondo."""

import tempfile
from pathlib import Path

import pytest

from ryzhuk_os import files


def test_two_saves_in_the_same_millisecond_are_still_a_conflict():
    root = Path(tempfile.mkdtemp())
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    opened = files.read(root, "a.py")
    first = files.write(root, "a.py", "x = 2\n", opened["mtime"], opened["sha256"])
    assert first["sha256"] != opened["sha256"]
    with pytest.raises(files.FileError):
        files.write(root, "a.py", "x = 3\n", opened["mtime"], opened["sha256"])
    assert (root / "a.py").read_text(encoding="utf-8") == "x = 2\n"


def test_the_returned_fingerprint_allows_the_next_save():
    root = Path(tempfile.mkdtemp())
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    opened = files.read(root, "a.py")
    first = files.write(root, "a.py", "x = 2\n", None, opened["sha256"])
    files.write(root, "a.py", "x = 3\n", None, first["sha256"])
    assert (root / "a.py").read_text(encoding="utf-8") == "x = 3\n"
