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
    "Generato da `scripts/estratto_errori.py` dal solo `errori.md`: non si modifica a mano. Solo le regole di "
    "gravità Medio, Grave e Critico, senza quelle superate da una voce («Supera le voci …»); il racconto di un "
    "errore si cerca nel registro con `grep -n '^| <numero> |'`. Le voci dei blocchi in corso stanno negli "
    "`errori-<tappa>.md`, finché `riunisci_errori.py` non le porta nel registro.\n\n"
)


# il prefisso è obbligatorio: «se l'output supera 30 KB» non è una voce superata
_SUPERA = re.compile(r"\b[Ss]upera (?:le voci|la voce) (\d+(?:(?:,\s*|\s+e\s+)\d+)*)")


def _voci(testo: str) -> list[tuple[str, str, str]]:
    voci = []
    for line in testo.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cols = _controlla.cells(line)
        if len(cols) != len(_controlla.COLUMNS) or not cols[0].isdigit():
            continue
        numero, _, gravita, _, regola = cols
        voci.append((numero, gravita, regola))
    return voci


def estratto(registro: str) -> str:
    """Regole utili del solo registro; una sua voce che dice «Supera le voci 24, 70 e 93» toglie quelle regole
    dall'estratto. I file `errori-<tappa>.md` restano fuori (tappe in parallelo non vanno in conflitto qui): le
    loro voci entrano con `riunisci_errori.py`, e fino ad allora gli esecutori le leggono nel file della tappa."""
    voci = _voci(registro)
    superate = {
        n for _, _, r in voci for m in _SUPERA.finditer(r) for n in re.findall(r"\d+", m.group(1))
    }
    righe = [f"- {n} [{g}] {r}" for n, g, r in voci if g in UTILI and r and n not in superate]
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
