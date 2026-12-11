#!/usr/bin/env python3
"""Hook PreToolUse su Read: niente file sopra 30 KB letti interi, e i limiti dei subagent.

Uscita 2 = lettura fermata, il motivo va all'assistente. Qualunque problema dell'hook stesso lascia passare.
Vale solo in Claude Code: con un altro assistente le stesse regole si seguono a mano.

Regole:
- Read senza `limit` (o `pages` per i PDF) di un file sopra 30 KB: si legge a pezzi (offset/limit), si cerca con
  Grep o si guarda l'indice con `scripts/outline.sh <file>`. Le immagini passano (si vedono, non si leggono);
- solo nei subagent (`limiti_agente.py`): avviso da 100 turni o 85k di contesto, letture ferme da 120 turni o 100k.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

MAX_LETTURA = 30_000  # byte
# immagini (si vedono), PDF (a pagine) e quaderni (a celle) li legge Read a modo suo
IMMAGINI = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".pdf", ".ipynb"}
GRANDE = (
    "lettura intera di {nome} ({kb} KB, sopra 30 KB): leggi solo la parte utile con offset e limit, "
    "cerca con Grep, o guarda l'indice con scripts/outline.sh <file>"
)


def _carica(nome: str):
    spec = importlib.util.spec_from_file_location(nome, Path(__file__).with_name(f"{nome}.py"))
    assert spec and spec.loader
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def problema(tool_input: dict) -> str:
    percorso = str(tool_input.get("file_path") or "")
    if (
        not percorso
        or tool_input.get("limit")
        or tool_input.get("pages")
        or tool_input.get("allow_large") is True
    ):
        return ""
    if Path(percorso).suffix.lower() in IMMAGINI or not os.path.isfile(percorso):
        return ""
    dimensione = os.path.getsize(percorso)
    if dimensione <= MAX_LETTURA:
        return ""
    return GRANDE.format(nome=Path(percorso).name, kb=dimensione // 1000)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        found = [problema(payload.get("tool_input") or {})]
    except Exception:  # un guasto dell'hook non ferma il lavoro
        return 0
    livello, testo = "", ""
    try:  # un guasto dei limiti spegne solo i limiti, mai la regola sui file grandi
        limiti = _carica("limiti_agente")
        livello, testo = limiti.stato(payload)
    except Exception:
        livello = ""
    if livello == "chiusura":
        found.append(testo)
    found = [f for f in found if f]
    if not found:
        if livello == "avviso":
            sys.stdout.write(limiti.avviso_json(testo))
        return 0
    sys.stderr.write("Lettura fermata:\n- " + "\n- ".join(found) + "\n")
    return 2


if __name__ == "__main__":
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
