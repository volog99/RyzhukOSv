#!/usr/bin/env python3
"""Blocca i file sotto `tests/` e `ryzhuk_os/` che esistono ma che il controllo di versione ignora.

Caso tipico: `_guardia_rete.py` con `.gitignore` che esclude `_*.py`: in locale il test passa, in CI il file manca.
Uso: python -I scripts/controlla_ignorati.py [percorso ...] (senza argomenti legge l'elenco dei file ignorati).
Esce con 1 e l'elenco dei file da rinominare o da aggiungere con `add -f`.
"""

import subprocess
import sys

CARTELLE = ("tests/", "ryzhuk_os/")
RUMORE = (
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".egg-info",
    "node_modules",
    "data",
)


def da_segnalare(files: list[str]) -> list[str]:
    """Percorsi sotto le cartelle controllate che non sono cache o dati locali."""
    out = []
    for f in files:
        f = f.replace("\\", "/")
        if not f.startswith(CARTELLE) or f.endswith(".pyc"):
            continue
        if any(p == r or p.endswith(r) for p in f.split("/") for r in RUMORE):
            continue
        out.append(f)
    return out


def main(argv: list[str] | None = None) -> int:
    files = list(sys.argv[1:] if argv is None else argv)
    if not files:
        files = subprocess.run(
            [
                "git",
                "ls-files",
                "--others",
                "--ignored",
                "--exclude-standard",
                "tests",
                "ryzhuk_os",
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
    trovati = da_segnalare(files)
    for f in trovati:
        sys.stderr.write(
            f"{f}: il file esiste ma viene ignorato, quindi non andrebbe in CI. "
            "Rinominalo (niente «_» iniziale) o aggiungilo con add -f.\n"
        )
    return 1 if trovati else 0


if __name__ == "__main__":
    sys.exit(main())
