#!/usr/bin/env python3
"""Estratto di `docs/ottimizzazione/errori.md` per gli agenti: solo le regole, senza il racconto dell'errore.

Gli esecutori leggono `regole-errori.md` (generato qui) al posto del registro intero: contesto più piccolo per tutti
i turni della tappa. Entrano le regole di gravità Medio, Grave e Critico; le Banali restano nel registro.
Uso: python -I scripts/estratto_errori.py              rigenera l'estratto
     python -I scripts/estratto_errori.py --controlla  esce con 1 se l'estratto non è aggiornato
`scripts/riunisci_errori.py` lo rigenera da solo a fine blocco; il test e l'hook pre-push ne controllano l'età.
"""

import importlib.util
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
    "Generato da `scripts/estratto_errori.py` da `errori.md`: non si modifica a mano. Solo le regole di gravità "
    "Medio, Grave e Critico; il racconto di un errore si cerca nel registro con `grep -n '^| <numero> |'`.\n\n"
)


def estratto(registro: str) -> str:
    righe = []
    for line in registro.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cols = _controlla.cells(line)
        if len(cols) != len(_controlla.COLUMNS) or not cols[0].isdigit():
            continue
        numero, _, gravita, _, regola = cols
        if gravita in UTILI and regola:
            righe.append(f"- {numero} [{gravita}] {regola}")
    return INTESTAZIONE + "\n".join(righe) + "\n"


def main(argv: list[str], folder: Path = FOLDER) -> int:
    registro = folder / "errori.md"
    uscita = folder / "regole-errori.md"
    atteso = estratto(registro.read_text(encoding="utf-8") if registro.exists() else "")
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
