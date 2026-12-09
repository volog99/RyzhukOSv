"""Weave finto (v0.7.1) per i test del ponte: stessa riga di comando, JSON su stdout.

Imita `weave --version`, `weave summary --json -- FILE`, `weave explain --json
[--summary] -- FILE` e `weave check --json` (che esce con 1 quando ha trovato
qualcosa, come il vero). Le opzioni `--fake-*`, prima del comando, scelgono il
comportamento da provare:

    --fake-version=X     risponde a `--version` con un'altra versione
    --fake-mode=slow     non risponde in tempo (dorme 30 secondi)
    --fake-mode=garbage  scrive testo che non e' JSON
    --fake-mode=crash    esce con 2 e un messaggio su stderr
    --fake-mode=env      restituisce i nomi delle variabili d'ambiente ricevute
    --fake-mode=argv     restituisce gli argomenti ricevuti
    --fake-mode=list     scrive un array JSON invece di un oggetto
    --fake-mode=flood    scrive senza fermarsi finche' non lo si ferma

Non usa rete e non legge file: il contenuto del file e' inventato dal nome.
"""

from __future__ import annotations

import json
import os
import sys
import time


def main(argv: list[str]) -> int:
    version = "0.7.1"
    mode = ""
    while argv and argv[0].startswith("--fake-"):
        option, _, value = argv.pop(0).partition("=")
        if option == "--fake-version":
            version = value
        elif option == "--fake-mode":
            mode = value
    if argv == ["--version"]:
        print("weave " + version)
        return 0
    if mode == "slow":
        time.sleep(30)
    if mode == "flood":
        chunk = b"x" * 65536
        while True:
            sys.stdout.buffer.write(chunk)
    if mode == "garbage":
        print("questo non e' JSON")
        return 0
    if mode == "crash":
        print("error: could not open repository", file=sys.stderr)
        return 2
    if mode == "list":
        print("[]")
        return 0
    if mode == "env":
        print(json.dumps({"env": sorted(os.environ)}))
        return 0
    if mode == "argv":
        print(json.dumps({"argv": argv}))
        return 0
    command = argv[0] if argv else ""
    rest = argv[1:]
    if "--json" not in rest:
        print("il ponte deve chiedere sempre --json", file=sys.stderr)
        return 2
    target = rest[rest.index("--") + 1] if "--" in rest else ""
    if command == "summary":
        print(
            json.dumps(
                {
                    "file": target,
                    "conflict_count": 1,
                    "conflicts": [
                        {
                            "entity": "alpha",
                            "kind": "function",
                            "complexity": "low",
                            "confidence": 0.9,
                            "refused_by": "",
                        }
                    ],
                },
                indent=2,
            )
        )
        return 0
    if command == "explain":
        print(json.dumps({"file": target, "summary": "--summary" in rest, "entities": []}))
        return 0
    if command == "check":
        print(json.dumps({"verdicts": [{"file": "mod.py", "verdict": "lost-lines"}]}))
        return 1
    print("error: unrecognized subcommand '" + command + "'", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
