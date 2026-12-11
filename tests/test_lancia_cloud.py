"""Controlli statici su scripts/lancia-cloud.ps1: lo script non viene mai eseguito."""

import re
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "lancia-cloud.ps1"


def test_nessun_percorso_personale() -> None:
    testo = SCRIPT.read_text(encoding="utf-8")
    assert not re.search(r"[A-Za-z]:\\|/Users/|\\Users\\", testo)
    assert "$PSScriptRoot" in testo


def test_solo_ascii() -> None:
    # Windows PowerShell 5.1 legge un file senza BOM come ANSI.
    assert SCRIPT.read_bytes().isascii()
