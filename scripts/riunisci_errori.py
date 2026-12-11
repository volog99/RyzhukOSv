#!/usr/bin/env python3
"""Chiusura del blocco: riunisce i file `docs/ottimizzazione/errori-<tappa>.md` in `errori.md` e li cancella.

Ogni tappa scrive le sue voci in un file suo (stesse colonne di `errori.md`, numero qualsiasi nella prima cella),
così le PR in parallelo non si contendono la stessa riga. Qui le righe della tabella si accodano in ordine naturale
del nome del file (t2 prima di t10), rinumerate dopo il numero più alto. Le voci scritte solo nella descrizione di
una PR si copiano prima in un file `errori-<tappa>.md`.
Uso: python -I scripts/riunisci_errori.py   (Windows: py -3 -I)
"""

# Adattato da SearchJob/scripts/riunisci_errori.py (progetto dello stesso autore).
import importlib.util
import os
import re
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "docs" / "ottimizzazione"
# Stesse regole del controllo: il file vicino si carica per percorso, perché con `-I` la cartella dello script non
# è nel percorso degli import.
_spec = importlib.util.spec_from_file_location(
    "controlla_errori", Path(__file__).with_name("controlla_errori.py")
)
assert _spec and _spec.loader
controlla = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(controlla)
_ROW = re.compile(r"^\|[^|]*\|")  # prima cella: il numero
_SKIP = re.compile(r"^\|\s*(#|-{3,})\s*\|")  # intestazione e separatore della tabella


def _natural(p: Path) -> list[int | str]:
    """Ordine naturale: `errori-t2` prima di `errori-t10`."""
    return [int(s) if s.isdigit() else s.lower() for s in re.split(r"(\d+)", p.name)]


def _rows(p: Path) -> list[str]:
    lines = (ln.strip() for ln in p.read_text(encoding="utf-8").splitlines())
    return [ln for ln in lines if _ROW.match(ln) and not _SKIP.match(ln)]


def _body(row: str) -> str:
    """La riga senza il numero: serve a riconoscere una voce già riunita."""
    return _ROW.sub("", row, count=1).strip()


def _number(row: str) -> str:
    return row.split("|")[1].strip()


def _renumber_agents(agents: Path, moves: dict[str, str]) -> None:
    """I riferimenti «errori-<tappa> <n>» di AGENTS.md (voci con «Nessun controllo») seguono la voce riunita."""
    if not moves or not agents.exists():
        return
    text = agents.read_text(encoding="utf-8")
    pattern = re.compile(
        r"(?<![\w-])("
        + "|".join(re.escape(k) for k in sorted(moves, key=len, reverse=True))
        + r")(?!\d)"
    )
    new = pattern.sub(lambda m: moves[m.group(1)], text)
    if new != text:
        agents.write_text(new, encoding="utf-8", newline="\n")


def merge(folder: Path = FOLDER) -> int:
    """Accoda le voci dei file per tappa a `errori.md`, li cancella e dice quante voci ha aggiunto.

    `errori.md` si sostituisce in un colpo (file temporaneo e `os.replace`) e i file per tappa si cancellano solo
    dopo; se una cancellazione fallisce, il giro dopo salta le voci già presenti. Un file senza righe di tabella
    riconosciute resta al suo posto, con un avviso. Con righe da sistemare (`controlla_errori.py`) non cambia nulla
    e solleva ValueError con «file:riga: problema»."""
    files = controlla.registry_files(folder)
    problems = controlla.check(files)
    if problems:
        raise ValueError("righe da sistemare prima di riunire:\n" + "\n".join(problems))
    registry = folder / "errori.md"
    text = registry.read_text(encoding="utf-8")
    top = max((int(n) for n in re.findall(r"^\| (\d+) \|", text, re.M)), default=0)
    numbers = {
        _body(ln): _number(ln) for ln in text.splitlines() if _ROW.match(ln) and not _SKIP.match(ln)
    }
    present = set(numbers)
    merged, rows = [], []
    moves: dict[str, str] = {}  # «errori-<tappa> <n>» -> «errori <nuovo n>»
    for p in sorted((f for f in files if f.name != "errori.md"), key=_natural):
        found = _rows(p)
        if not found:
            print(
                f"avviso: {p.name} senza righe di tabella riconosciute, lasciato al suo posto",
                file=sys.stderr,
            )
            continue
        merged.append(p)
        for ln in found:
            if _body(ln) not in present:
                present.add(_body(ln))
                rows.append(ln)
                numbers[_body(ln)] = str(top + len(rows))
            moves[f"{p.stem} {_number(ln)}"] = f"errori {numbers[_body(ln)]}"
    if rows:
        new = [_ROW.sub(f"| {top + 1 + i} |", ln, count=1) for i, ln in enumerate(rows)]
        tmp = registry.with_name(registry.name + ".tmp")
        try:
            tmp.write_text(
                text.rstrip("\n") + "\n" + "\n".join(new) + "\n", encoding="utf-8", newline="\n"
            )
            os.replace(tmp, registry)
        finally:
            tmp.unlink(missing_ok=True)
    _renumber_agents(folder.parents[1] / "AGENTS.md", moves)
    for p in merged:
        p.unlink()
    return len(rows)


if __name__ == "__main__":
    try:
        n = merge()
    except ValueError as exc:
        sys.exit(str(exc))
    print(f"errori.md: {n} voci aggiunte, file per tappa cancellati", file=sys.stderr)
    # l'estratto per gli agenti segue il registro (scripts/estratto_errori.py)
    _est = importlib.util.spec_from_file_location(
        "estratto_errori", Path(__file__).with_name("estratto_errori.py")
    )
    if _est and _est.loader and n:
        estratto = importlib.util.module_from_spec(_est)
        _est.loader.exec_module(estratto)
        estratto.main([], FOLDER)
        print("regole-errori.md rigenerato", file=sys.stderr)
