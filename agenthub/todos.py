"""La lista personale delle cose da fare, per agente.

Separata dalla coda `compiti` (che e' condivisa e visibile all'operatore):
questa e' la lista che un agente tiene per se' durante una sessione di lavoro,
e che gli viene mostrata nel prompt a ogni turno.
"""

from __future__ import annotations

import json
import re

FENCE = re.compile(r"```(?:todo|da-fare)\s*\n(.*?)```", re.S)
MAX_OPEN = 8


def parse(text: str) -> list[dict]:
    """Le operazioni sulla lista scritte in una risposta."""
    found = []
    for match in FENCE.finditer(text or ""):
        for line in match.group(1).splitlines():
            line = line.strip().rstrip(",")
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and row.get("azione"):
                found.append(row)
    return found[:MAX_OPEN]


def apply(store, agent: dict, operations: list[dict]) -> str:
    """Esegue le operazioni e riporta cosa e' cambiato."""
    lines = []
    for row in operations:
        action = (row.get("azione") or "").strip().lower()
        text = (row.get("testo") or "").strip()
        todo_id = (row.get("id") or "").strip()
        if action in ("aggiungi", "add", "nuovo"):
            if not text:
                lines.append("→ todo/aggiungi\n[errore] manca il testo")
                continue
            made = store.add_todo(agent["id"], text)
            lines.append(f"→ todo/aggiungi\n[fatto] {made['id']}")
        elif action in ("fatto", "done", "chiudi"):
            target = todo_id or _match_id(store, agent["id"], text)
            if not target:
                lines.append("→ todo/fatto\n[errore] non trovo la voce")
                continue
            store.update_todo(target, state="fatta")
            lines.append("→ todo/fatto\n[fatto]")
        elif action in ("togli", "remove"):
            target = todo_id or _match_id(store, agent["id"], text)
            if not target:
                lines.append("→ todo/togli\n[errore] non trovo la voce")
                continue
            store.update_todo(target, state="tolta")
            lines.append("→ todo/togli\n[fatto]")
        else:
            lines.append(f"→ todo/?\n[errore] azione «{action}» sconosciuta")
    return "\n\n".join(lines)


def _match_id(store, agent_id: str, text: str) -> str:
    for row in store.todos(agent_id):
        if row["state"] == "aperto" and text and text in row["text"]:
            return row["id"]
    return ""


def open_text(store, agent_id: str) -> str:
    """Le voci aperte, da mostrare nel prompt."""
    rows = [t for t in store.todos(agent_id) if t["state"] == "aperto"][:MAX_OPEN]
    if not rows:
        return ""
    return "TUE COSE DA FARE (in corso):\n" + "\n".join(
        f"- {t['text']}" for t in rows)
