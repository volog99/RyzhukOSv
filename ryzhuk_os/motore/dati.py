"""Dati del motore fuori dal codice (spec motore, 2.1 e 2.4): fasi e ritorni, soglie predefinite, principi.

I file stanno in `schemas/motore/`. Le soglie qui sono solo i valori predefiniti: gli override del capo
si leggono da `permissions.setting` nel nucleo, mai da un plugin.
"""

from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from ryzhuk_os.contracts.motore import Fase

CARTELLA = Path(__file__).resolve().parents[2] / "schemas" / "motore"


@lru_cache(maxsize=None)
def _leggi(nome: str) -> Any:
    return json.loads((CARTELLA / nome).read_text(encoding="utf-8"))


def carica_fasi() -> tuple[Fase, ...]:
    return tuple(Fase.from_dict(fase) for fase in _leggi("fasi.json")["fasi"])


def carica_ritorni() -> list[dict]:
    """Ritorni ammessi dal percorso normale (domande, revisione con difetti), con il loro tetto."""
    return copy.deepcopy(_leggi("fasi.json")["ritorni"])


def soglie_predefinite() -> dict[str, float]:
    return dict(_leggi("soglie.default.json")["soglie"])


def carica_principi() -> list[dict]:
    return copy.deepcopy(_leggi("principi.json")["principi"])
