#!/usr/bin/env python3
"""Estratto di `docs/ottimizzazione/errori.md` per gli agenti: solo le regole, senza il racconto dell'errore.

Gli esecutori leggono `regole-errori.md` (generato qui) al posto del registro intero: contesto più piccolo per tutti
i turni della tappa. Entrano le regole di gravità Medio, Grave e Critico; le Banali restano nel registro.
Uso: python -I scripts/estratto_errori.py              rigenera l'estratto
     python -I scripts/estratto_errori.py --controlla  esce con 1 se l'estratto non è aggiornato
`scripts/riunisci_errori.py` lo rigenera da solo a fine blocco; il test e l'hook pre-push ne controllano l'età.
"""

import importlib.util
import re
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "docs" / "ottimizzazione"
# il file vicino si carica per percorso: con `-I` la cartella dello script non è negli import
_spec = importlib.util.spec_from_file_location(
    "controlla_errori", Path(__file__).with_name("controlla_errori.py")
)
assert _spec and _spec.loader
_controlla = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_controlla)
UTILI = ("Medio", "Grave", "Critico")
INTESTAZIONE = (
    "# Regole dagli errori (estratto)\n\n"
    "Generato da `scripts/estratto_errori.py` da `errori.md` e dagli `errori-<tappa>.md` non ancora riuniti "
    "(numero `<tappa>-<n>`): non si modifica a mano. Solo le regole di gravità Medio, Grave e Critico, senza "
    "quelle superate; il racconto di un errore si cerca nel registro con `grep -n '^| <numero> |'`.\n\n"
)


_SUPERA = re.compile(r"\b[Ss]upera (?:le voci |la voce )?(\d+(?:(?:,\s*|\s+e\s+)\d+)*)")


def _voci(testo: str) -> list[tuple[str, str, str]]:
    voci = []
    for line in testo.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cols = _controlla.cells(line)
        if len(cols) != len(_controlla.COLUMNS) or not cols[0].isdigit():
            continue
        numero, _, gravita, _, regola = cols
        if gravita in UTILI and regola:
            voci.append((numero, gravita, regola))
    return voci


def estratto(registro: str, tappe: dict[str, str] | None = None) -> str:
    """Regole utili del registro e dei file `errori-<tappa>.md` non ancora riuniti; una voce di tappa che dice
    «Supera le voci 24, 70 e 93» toglie quelle regole del registro dall'estratto (il registro non si tocca)."""
    aggiunte = [
        (f"{t}-{n}", g, r) for t, testo in sorted((tappe or {}).items()) for n, g, r in _voci(testo)
    ]
    superate = {
        n
        for _, _, r in aggiunte
        for m in _SUPERA.finditer(r)
        for n in re.findall(r"\d+", m.group(1))
    }
    righe = [f"- {n} [{g}] {r}" for n, g, r in _voci(registro) + aggiunte if n not in superate]
    return INTESTAZIONE + "\n".join(righe) + "\n"


def main(argv: list[str], folder: Path = FOLDER) -> int:
    registro = folder / "errori.md"
    uscita = folder / "regole-errori.md"
    tappe = {
        p.stem[len("errori-") :]: p.read_text(encoding="utf-8") for p in folder.glob("errori-*.md")
    }
    atteso = estratto(registro.read_text(encoding="utf-8") if registro.exists() else "", tappe)
    if "--controlla" in argv:
        attuale = uscita.read_text(encoding="utf-8") if uscita.exists() else ""
        if attuale != atteso:
            print(f"{uscita.name} non è aggiornato: python -I scripts/estratto_errori.py")
            return 1
        return 0
    uscita.write_text(atteso, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
