"""La coda di compiti: cosa c'e' da fare, chi lo sta facendo, cosa e' finito.

Una lista sola, visibile sempre, che si muove da sola. Non e' un gestore di
progetti: e' il foglio appeso al muro del cantiere, dove chiunque passi —
tu o un modello — scrive una riga e chiunque guardi vede subito a che punto
si e'.

Quattro stati e basta:

    da fare     nessuno l'ha ancora preso
    in corso    qualcuno ci sta lavorando adesso
    fatta       finita, e resta scritto chi l'ha chiusa
    bloccata    ferma per un motivo che deve essere detto

Gli agenti la usano come usano tutto il resto qui: un blocco recintato dentro
una risposta normale. Ogni modifica — aggiunta, cambio di stato, chiusura —
finisce nel registro firmato e viene annunciata alla pagina nello stesso
istante, perche' una coda aggiornata domani e' una coda inutile.
"""

from __future__ import annotations

import json
import re

BLOCK = re.compile(r"```(?:compito|compiti|task)\s*\n(.*?)```", re.S)

MAX_OPS = 8  # per risposta: oltre, e' un elenco, non un lavoro

PROTOCOL = """C'e' una coda di compiti condivisa, visibile all'operatore in
tempo reale. Per usarla scrivi:

```compito
{"nuovo": "titolo breve del compito", "dettaglio": "cosa va fatto", "a": "NomeAgente"}
{"stato": "titolo o identificativo", "a": "in corso"}
{"fatta": "titolo o identificativo"}
{"bloccata": "titolo o identificativo", "perche": "cosa manca"}
```

Apri un compito per ogni pezzo di lavoro che qualcuno deve poter vedere da
fuori, e chiudilo appena e' finito. Gli stati sono: da fare, in corso, fatta,
bloccata. Non aprire compiti per cose che stai facendo dentro questa stessa
risposta.
"""

STATI = ("da fare", "in corso", "fatta", "bloccata")


def parse(text: str) -> list[dict]:
    """Le operazioni sulla coda dentro una risposta, una per riga JSON."""
    found: list[dict] = []
    for match in BLOCK.finditer(text or ""):
        for line in match.group(1).splitlines():
            line = line.strip().rstrip(",")
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and row:
                found.append(row)
            if len(found) >= MAX_OPS:
                return found
    return found


def _find(store, wanted: str) -> dict | None:
    """Un compito per identificativo o per titolo, come lo nomina l'agente."""
    wanted = (wanted or "").strip()
    if not wanted:
        return None
    exact = store.task(wanted)
    if exact:
        return exact
    lowered = wanted.lower()
    for task in store.tasks(500):
        if task["title"].strip().lower() == lowered:
            return task
    for task in store.tasks(500):
        if lowered in task["title"].strip().lower():
            return task
    return None


def apply(store, agent: dict, operations: list[dict]) -> list[str]:
    """Esegue le operazioni e ritorna una riga di resoconto per ciascuna."""
    agent = agent or {}
    who = agent.get("name") or "operatore"
    lines: list[str] = []

    for operation in operations[:MAX_OPS]:
        if operation.get("nuovo"):
            owner = str(operation.get("a") or "").strip()
            owner_id = ""
            if owner:
                match = next(
                    (a for a in store.agents() if a["name"].lower() == owner.lower()),
                    None,
                )
                if match:
                    owner_id, owner = match["id"], match["name"]
            try:
                task = store.add_task(
                    str(operation["nuovo"]),
                    str(operation.get("dettaglio") or ""),
                    owner_id=owner_id,
                    owner_name=owner,
                    author=who,
                )
            except ValueError as error:
                lines.append(f"[compito rifiutato] {error}")
                continue
            store.note_action("compito", "fatto", agent, f"aperto: {
                    task['title']}", task["id"])
            lines.append(f"[compito aperto] {task['title']}")
            continue

        wanted = (
            operation.get("stato")
            or operation.get("fatta")
            or operation.get("bloccata")
            or operation.get("compito")
            or ""
        )
        task = _find(store, str(wanted))
        if not task:
            lines.append(f"[compito non trovato] {wanted}")
            continue

        if "fatta" in operation:
            state = "fatta"
        elif "bloccata" in operation:
            state = "bloccata"
        else:
            state = str(operation.get("a") or "").strip().lower()
        if state not in STATI:
            lines.append(f"[stato sconosciuto] {state or '(vuoto)'}")
            continue

        fields = {"state": state}
        if state == "in corso" and not task["ownerName"]:
            fields["ownerId"] = agent.get("id", "")
            fields["ownerName"] = who
        why = str(operation.get("perche") or "").strip()
        if why:
            detail = (task["detail"] + "\n" if task["detail"] else "") + why
            fields["detail"] = detail[:2000]
        updated = store.update_task(task["id"], **fields)
        store.note_action("compito", "fatto", agent, f"{
                updated['title']} → {state}", why)
        lines.append(f"[compito {state}] {updated['title']}")

    return lines
