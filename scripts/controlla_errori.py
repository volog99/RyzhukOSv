#!/usr/bin/env python3
"""Controlla il registro degli errori: ogni riga di tabella di `docs/ottimizzazione/errori.md` e `errori-*.md` ha
5 colonne, una regola e una gravità della scala ufficiale (Banale, Medio, Grave, Critico).

Come su GitHub, ogni «|» divide le celle, anche dentro `codice`: nel testo si scrive «\\|».
Uso: python -I scripts/controlla_errori.py   (Windows: py -3 -I). Esce con 1 e «file:riga: problema» se trova
righe da sistemare. `riunisci_errori.py` usa le stesse funzioni prima di accodare le voci.
"""

# Adattato da SearchJob/scripts/controlla_errori.py (progetto dello stesso autore).
import re
import sys
from itertools import pairwise
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "docs" / "ottimizzazione"
COLUMNS = ["#", "Errore", "Gravità", "Fase/Task", "Regola applicata"]
SCALE = ("Banale", "Medio", "Grave", "Critico")
_SPLIT = re.compile(r"(?<!\\)\|")


def cells(line: str) -> list[str]:
    """Celle di una riga di tabella; «\\|» resta testo («|»)."""
    row = line.strip().removeprefix("|")
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    return [c.strip().replace("\\|", "|") for c in _SPLIT.split(row)]


def _separator(cols: list[str]) -> bool:
    """Riga «|---|:--:|» della tabella: almeno un «-» e celle fatte solo di «-», «:» e spazi."""
    text = "".join(cols)
    return "-" in text and set(text) <= set("-: ")


def _problem(cols: list[str]) -> str | None:
    if len(cols) < len(COLUMNS):
        return (
            f"{len(cols)} colonne invece di {len(COLUMNS)}: manca {', '.join(COLUMNS[len(cols) :])}"
        )
    if len(cols) > len(COLUMNS):
        return (
            f"{len(cols)} colonne invece di {len(COLUMNS)}: un «|» nel testo, anche dentro `codice`, "
            "si scrive «\\|»"
        )
    # 5 celle per caso, ma un «|» ha spezzato un `codice`: due celle vicine con backtick dispari
    odd = [c.count("`") % 2 == 1 for c in cols]
    if any(a and b for a, b in pairwise(odd)):
        return "un «|» dentro `codice` divide la cella: si scrive «\\|»"
    _, error, severity, _, rule = cols
    if not error:
        return "errore vuoto"
    if severity not in SCALE:
        return f"gravità «{severity}» fuori scala: usa {', '.join(SCALE)}"
    if not rule:
        return "regola applicata vuota: scrivi la regola che evita di ripetere l'errore"
    return None


def check(paths: list[Path]) -> list[str]:
    """Problemi delle righe di tabella, come «file:riga: problema»; lista vuota se è tutto in ordine."""
    problems = []
    for path in paths:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip().startswith("|"):
                continue
            cols = cells(line)
            if _separator(cols):
                continue
            if cols[0] == "#":
                header = " | ".join(COLUMNS)
                found = None if cols == COLUMNS else f"intestazione diversa da «| {header} |»"
            else:
                found = _problem(cols)
            if found:
                problems.append(f"{path}:{n}: {found}")
    return problems


def registry_files(folder: Path = FOLDER) -> list[Path]:
    """`errori.md` (se c'è) e i file per tappa `errori-*.md`."""
    main = [folder / "errori.md"] if (folder / "errori.md").exists() else []
    return main + sorted(folder.glob("errori-*.md"))


def main(folder: Path = FOLDER) -> int:
    problems = check(registry_files(folder))
    sys.stderr.writelines(p + "\n" for p in problems)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
