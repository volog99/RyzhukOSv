"""ccusage finto (20.1.2) per i test del ponte: stessa riga di comando, JSON su stdout.

Imita `ccusage --version`, `ccusage [AGENTE] daily|monthly|session --json --offline
[--since AAAAMMGG]`. Le opzioni `--fake-*`, prima del comando, scelgono il comportamento:

    --fake-version=X     risponde a `--version` con un'altra versione
    --fake-mode=slow     non risponde in tempo (dorme 30 secondi)
    --fake-mode=garbage  scrive testo che non e' JSON
    --fake-mode=crash    esce con 1 e un messaggio su stderr
    --fake-mode=env      restituisce i nomi e i valori delle variabili ricevute
    --fake-mode=argv     restituisce gli argomenti ricevuti

Non usa rete e non legge i log delle CLI: i numeri sono inventati.
"""

from __future__ import annotations

import json
import os
import sys
import time

AGENTS = ("claude", "codex", "gemini", "copilot")
REPORTS = ("daily", "monthly", "session")


def main(argv: list[str]) -> int:
    version = "20.1.2"
    mode = ""
    while argv and argv[0].startswith("--fake-"):
        option, _, value = argv.pop(0).partition("=")
        if option == "--fake-version":
            version = value
        elif option == "--fake-mode":
            mode = value
    if argv == ["--version"]:
        print("ccusage " + version)
        return 0
    if mode == "slow":
        time.sleep(30)
    if mode == "garbage":
        print("questo non e' JSON")
        return 0
    if mode == "crash":
        print("Error: failed to read usage data", file=sys.stderr)
        return 1
    if mode == "env":
        print(json.dumps({"env": dict(os.environ)}))
        return 0
    if mode == "argv":
        print(json.dumps({"argv": argv}))
        return 0
    agent = argv.pop(0) if argv and argv[0] in AGENTS else ""
    report = argv[0] if argv else ""
    if report not in REPORTS or "--json" not in argv or "--offline" not in argv:
        print("il ponte deve chiedere un rapporto con --json --offline", file=sys.stderr)
        return 2
    row = {"inputTokens": 1200, "outputTokens": 300, "totalTokens": 1500}
    cost = "costUSD" if agent == "codex" else "totalCost"
    print(
        json.dumps(
            {
                report: [dict(row, date="2026-12-10", **{cost: 0.42})],
                "totals": dict(row, **{cost: 0.42}),
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
