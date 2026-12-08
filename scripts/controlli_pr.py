#!/usr/bin/env python3
"""Decide se una PR si può unire leggendo `gh pr view <n> --json statusCheckRollup,isDraft` dallo stdin.

  esito  stampa «unisci N/N verdi», «rilancia <run> <nome>» (un solo controllo rosso, tutti gli altri verdi)
         oppure «no <motivo>». Servono N controlli `quality (...)` finiti e verdi, N = CONTROLLI_ATTESI (8: matrice
         di 4 versioni di Python per gli eventi push e pull_request), con almeno EVENTI_PER_CONTROLLO (2) verdi per ogni nome distinto; una PR in bozza non si unisce.
  runs   stampa gli id dei run dei controlli, uno per riga.

Ogni modifica a questo file o a `scripts/unisci-tappa.sh` ha una revisione indipendente prima dell'unione.
Uso: gh pr view <n> --json statusCheckRollup,isDraft | python -I scripts/controlli_pr.py esito
"""

# Adattato da SearchJob/scripts/controlli_pr.py (progetto dello stesso autore), ridotto alla CI di Ryzhuk OS.
import json
import os
import re
import sys

PREFIX = "quality"
# Eventi che producono un controllo per ogni versione (push e pull_request): servono tanti verdi con lo stesso nome.
EVENTI_PER_CONTROLLO = 2
_RUN = re.compile(r"/actions/runs/(\d+)/")


def expected() -> int:
    try:
        return int(os.environ.get("CONTROLLI_ATTESI", "8"))
    except ValueError:
        return 8


def norm(check: dict) -> str:
    """«ok», «skip», «ko» o «att» (in corso) per un CheckRun o uno StatusContext."""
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
    return "skip" if conclusion in ("SKIPPED", "NEUTRAL") else "ko"


def name(check: dict) -> str:
    return str(check.get("name") or check.get("context") or "")


def run_id(check: dict) -> str | None:
    match = _RUN.search(str(check.get("detailsUrl") or check.get("targetUrl") or ""))
    return match.group(1) if match else None


def esito(data: dict) -> str:
    if data.get("isDraft"):
        return "no PR in bozza"
    checks = data.get("statusCheckRollup") or []
    states = [(c, norm(c)) for c in checks]
    waiting = [name(c) for c, s in states if s == "att"]
    if waiting:
        return f"no {len(waiting)} controlli in corso"
    red = [c for c, s in states if s == "ko"]
    green = [c for c, s in states if s == "ok" and name(c).startswith(PREFIX)]
    want = expected()
    # Ogni `quality (3.x)` deve avere almeno 2 controlli verdi (push e pull_request), per nome distinto: otto verdi
    # tutti della stessa versione non bastano.
    per_nome: dict[str, int] = {}
    for c in green:
        per_nome[name(c)] = per_nome.get(name(c), 0) + 1
    complete = [n for n, k in per_nome.items() if k >= EVENTI_PER_CONTROLLO]
    if not red and len(green) >= want and len(complete) >= -(-want // EVENTI_PER_CONTROLLO):
        return f"unisci {len(green)}/{want} verdi"
    if len(red) == 1 and len(green) >= want - 1 and run_id(red[0]):
        return f"rilancia {run_id(red[0])} {name(red[0])}"
    return f"no {len(green)}/{want} verdi, {len(red)} rossi"


def runs(data: dict) -> list[str]:
    found = {run_id(c) for c in data.get("statusCheckRollup") or []}
    return sorted(r for r in found if r)


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in ("esito", "runs"):
        print("Uso: controlli_pr.py esito|runs  (JSON di gh pr view dallo stdin)", file=sys.stderr)
        return 2
    try:
        data = json.load(sys.stdin)
    except ValueError:
        data = {}
    if argv[1] == "esito":
        print(esito(data) if data else "no controlli non letti")
    else:
        print("\n".join(runs(data)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
