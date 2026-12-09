#!/usr/bin/env python3
"""Blocca le bozze di PR nella radice del repo: i file `pr-*.md` e `pr.md` tracciati da git.

Le note di passaggio e il testo della PR vanno nella descrizione della PR (`gh pr create --body-file -`), non in un
file del repo. Uso: python -I scripts/controlla_radice.py [file ...] (senza argomenti legge `git ls-files`).
Esce con 1 e l'elenco dei file da togliere con `git rm`.
"""

import fnmatch
import subprocess
import sys

PATTERNS = ("pr.md", "pr-*.md")


def bozze(files: list[str]) -> list[str]:
    """I file della radice (senza «/») che sono bozze di PR."""
    return [f for f in files if "/" not in f and any(fnmatch.fnmatch(f, p) for p in PATTERNS)]


def main(argv: list[str] | None = None) -> int:
    files = list(sys.argv[1:] if argv is None else argv)
    if not files:
        files = subprocess.run(
            ["git", "ls-files"], capture_output=True, text=True, check=True
        ).stdout.splitlines()
    trovate = bozze(files)
    for f in trovate:
        sys.stderr.write(
            f"{f}: bozza di PR nella radice. Metti il testo nella descrizione della PR e togli il file (git rm).\n"
        )
    return 1 if trovate else 0


if __name__ == "__main__":
    sys.exit(main())
