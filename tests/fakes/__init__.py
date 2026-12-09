"""Programmi finti per i test dei ponti (spec «Plancia della squadra», sez. 10.1).

Ogni ponte P ha qui un programma finto che risponde in JSON su stdout come il
programma vero: nei test non girano mai binari veri, rete o token.
"""

from __future__ import annotations

import sys
from pathlib import Path

FAKES = Path(__file__).resolve().parent


def program(name: str, *options: str) -> list[str]:
    """La riga di comando che avvia un programma finto, con le sue opzioni."""
    return [sys.executable, "-I", str(FAKES / (name + ".py")), *options]
