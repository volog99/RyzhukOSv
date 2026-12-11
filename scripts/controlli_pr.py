#!/usr/bin/env python3
"""Decide se una PR si può unire leggendo dallo stdin due JSON, uno dopo l'altro:
`gh pr view <n> --json statusCheckRollup,isDraft` e `gh pr checks <n> --json name,event,link` (l'evento del run).

  esito  stampa «unisci K/N verdi», «rilancia <run> <nome>» (un solo controllo rosso, e con quello verde si unirebbe)
         oppure «no <motivo>». Si unisce solo se:
         - la PR non è in bozza e nessun controllo è in corso o rosso;
         - ogni versione della matrice (VERSIONI: `quality (3.10)`…`quality (3.13)`) ha un controllo verde di un run
           `pull_request` (il merge con main): 4 verdi di una sola versione non bastano, e una PR che non ha mai avuto
           un run `pull_request` (in conflitto fin dall'apertura) resta chiusa. Una PR andata in conflitto dopo un
           giro verde ha ancora quei verdi: qui risulta «unisci», ma il merge lo rifiuta GitHub (non è unibile);
         - i controlli `quality` verdi sono almeno N = CONTROLLI_ATTESI (4 di serie: un controllo per versione).
         Un controllo annullato (CANCELLED o STALE: giro superato, annullato dalla `concurrency` del workflow) non
         conta né come verde né come rosso. I branch col workflow vecchio (push e pull_request, 8 controlli) si
         uniscono con le stesse regole: i controlli push devono essere verdi, oppure annullati (un push superato
         da uno nuovo), purché ogni versione abbia il suo verde `pull_request`.
  runs   stampa gli id dei run dei controlli, uno per riga (basta il primo JSON).

Ogni modifica a questo file o a `scripts/unisci-tappa.sh` ha una revisione indipendente prima dell'unione.
Uso: { gh pr view <n> --json statusCheckRollup,isDraft; gh pr checks <n> --json name,event,link; } |
     python -I scripts/controlli_pr.py esito
"""

# Adattato da SearchJob/scripts/controlli_pr.py (progetto dello stesso autore), ridotto alla CI di Ryzhuk OS.
import json
import os
import re
import sys

PREFIX = "quality"
# Matrice di .github/workflows/tests.yml (un test controlla che coincidano).
VERSIONI = ("3.10", "3.11", "3.12", "3.13")
EVENTO_PR = "pull_request"
ATTESI_DI_SERIE = len(VERSIONI)
_RUN = re.compile(r"/actions/runs/(\d+)/")


def expected() -> int:
    try:
        return int(os.environ.get("CONTROLLI_ATTESI", "") or ATTESI_DI_SERIE)
    except ValueError:
        return ATTESI_DI_SERIE


def norm(check: dict) -> str:
    """«ok», «skip», «ko», «att» (in corso) o «annullato» per un CheckRun o uno StatusContext."""
    if "status" not in check or check.get("status") is None:  # StatusContext
        state = check.get("state")
        if state == "SUCCESS":
            return "ok"
        return "att" if state in ("PENDING", "EXPECTED") else "ko"
    if check.get("status") != "COMPLETED":
        return "att"
    conclusion = check.get("conclusion")
    if conclusion == "SUCCESS":
        return "ok"
    if conclusion in ("CANCELLED", "STALE"):
        return "annullato"
    return "skip" if conclusion in ("SKIPPED", "NEUTRAL") else "ko"


def name(check: dict) -> str:
    return str(check.get("name") or check.get("context") or "")


def _run_of(url: object) -> str | None:
    match = _RUN.search(str(url or ""))
    return match.group(1) if match else None


def run_id(check: dict) -> str | None:
    return _run_of(check.get("detailsUrl") or check.get("targetUrl"))


def events_by_run(checks: list) -> dict[str, str]:
    """Run → evento, dalle voci di `gh pr checks --json name,event,link`."""
    found: dict[str, str] = {}
    for item in checks:
        run = _run_of(item.get("link")) if isinstance(item, dict) else None
        if run and item.get("event"):
            found[run] = str(item["event"])
    return found


def _verdetto(states: list, eventi: dict[str, str]) -> str:
    green = [c for c, s in states if s == "ok" and name(c).startswith(PREFIX)]
    want = expected()
    pr_green = {name(c) for c in green if eventi.get(run_id(c) or "") == EVENTO_PR}
    missing = [f"{PREFIX} ({v})" for v in VERSIONI if f"{PREFIX} ({v})" not in pr_green]
    if missing:
        return f"no {len(green)}/{want} verdi, senza verde {EVENTO_PR}: {', '.join(missing)}"
    if len(green) < want:
        return f"no {len(green)}/{want} verdi"
    return f"unisci {len(green)}/{want} verdi"


def esito(data: dict, eventi: dict[str, str] | None) -> str:
    if data.get("isDraft"):
        return "no PR in bozza"
    checks = data.get("statusCheckRollup") or []
    states = [(c, norm(c)) for c in checks]
    waiting = [name(c) for c, s in states if s == "att"]
    if waiting:
        return f"no {len(waiting)} controlli in corso"
    if eventi is None:
        if checks:
            return "no eventi dei controlli non letti (gh pr checks)"
        eventi = {}
    red = [c for c, s in states if s == "ko"]
    if not red:
        return _verdetto(states, eventi)
    # Un solo rosso si rilancia solo se, diventato verde, la PR si unirebbe: mai con una versione mancante.
    if len(red) == 1 and run_id(red[0]):
        ipotesi = [(c, "ok" if c is red[0] else s) for c, s in states]
        if _verdetto(ipotesi, eventi).startswith("unisci"):
            return f"rilancia {run_id(red[0])} {name(red[0])}"
    green = sum(1 for c, s in states if s == "ok" and name(c).startswith(PREFIX))
    return f"no {green}/{expected()} verdi, {len(red)} rossi"


def runs(data: dict) -> list[str]:
    found = {run_id(c) for c in data.get("statusCheckRollup") or []}
    return sorted(r for r in found if r)


def read_documents(text: str) -> list:
    """I JSON concatenati dello stdin, in ordine; si ferma al primo non leggibile."""
    decoder = json.JSONDecoder()
    found: list[object] = []
    index = 0
    while True:
        while index < len(text) and text[index].isspace():
            index += 1
        if index >= len(text):
            return found
        try:
            value, index = decoder.raw_decode(text, index)
        except ValueError:
            return found
        found.append(value)


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in ("esito", "runs"):
        print(
            "Uso: controlli_pr.py esito|runs  (JSON di gh pr view e gh pr checks dallo stdin)",
            file=sys.stderr,
        )
        return 2
    documents = read_documents(sys.stdin.read())
    data = documents[0] if documents and isinstance(documents[0], dict) else {}
    eventi = (
        events_by_run(documents[1])
        if len(documents) > 1 and isinstance(documents[1], list)
        else None
    )
    if argv[1] == "esito":
        print(esito(data, eventi) if data else "no controlli non letti")
    else:
        print("\n".join(runs(data)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
