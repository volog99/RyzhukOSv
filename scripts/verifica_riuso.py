"""Controllo delle mappe di riuso in `docs/riuso/` (tappa S11, criterio 20).

Ogni documento ha la riga `Commit: <sha>` e una tabella con le colonne
`Id | Modulo | Modo | Sorgente (file:riga) | Licenza | Nostro | Note`.
Una riga passa se:
- il modo è C, R, P, V, E oppure N («nessun pezzo utile»);
- la colonna Sorgente ha almeno un `percorso:riga` (anche `percorso:da-a`);
- una riga C ha la licenza;
- una riga N ha il motivo nelle Note.

Uso: `python scripts/verifica_riuso.py docs/riuso/H-mission-control.md docs/riuso/I-searchjob.md`
"""

from __future__ import annotations

import pathlib
import re
import sys

MODI = {"C", "R", "P", "V", "E", "N"}
FILE_RIGA = re.compile(r"(?<![\w/:.\\-])([\w./\\-]+):(\d+)(?:-\d+)?(?!\d)")
SENZA_ESTENSIONE = {"Dockerfile", "Makefile", "Procfile", "Justfile", "LICENSE", "README"}
DOMINI = {"com", "org", "net", "io", "it", "eu", "dev", "app", "ai"}
LICENZA_NOTA = re.compile(
    r"^(MIT|BSD[\w.-]*|Apache-2\.0|A?GPL[\w.+-]*|LGPL[\w.+-]*|ISC|MPL[\w.-]*|nessuna(?: \(.*\))?)$",
    re.IGNORECASE,
)
COMMIT = re.compile(r"^[-*]?\s*Commit:\s*[0-9a-f]{7,40}\b", re.MULTILINE)
VUOTI = {"", "-", "—", "–"}


def _celle(riga: str) -> list[str]:
    corpo = riga.strip().strip("|")
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", corpo)]


def ha_file_riga(cella: str) -> bool:
    """C'è almeno un `percorso:riga` vero (non un URL né host:porta)?"""
    for m in FILE_RIGA.finditer(cella):
        nome = m.group(1)
        base = nome.replace("\\", "/").rsplit("/", 1)[-1]
        if "." in base.strip("."):
            ext = base.rsplit(".", 1)[-1].lower()
            if "/" not in nome and ext in DOMINI:
                continue
            return True
        if base in SENZA_ESTENSIONE:
            return True
    return False


def problemi(testo: str) -> list[str]:
    """Elenco dei problemi del documento (vuoto = a posto)."""
    trovati: list[str] = []
    if not COMMIT.search(testo):
        trovati.append("manca la riga «Commit: <sha>» del sorgente letto")
    righe = 0
    colonne: dict[str, int] = {}
    for numero, riga in enumerate(testo.splitlines(), start=1):
        if not riga.lstrip().startswith("|"):
            colonne = {}
            continue
        celle = _celle(riga)
        minuscole = [c.lower() for c in celle]
        if "modo" in minuscole:
            colonne = {n: minuscole.index(n) for n in ("modo", "licenza", "note") if n in minuscole}
            colonne["fonte"] = next(
                (i for i, c in enumerate(minuscole) if c.startswith("sorgente")), -1
            )
            continue
        if not colonne or set(riga.replace("|", "").strip()) <= set("-: "):
            continue
        righe += 1
        dove = f"riga {numero}"

        def cella(nome: str, celle: list[str] = celle) -> str:
            indice = colonne.get(nome, -1)
            return celle[indice] if 0 <= indice < len(celle) else ""

        modo = cella("modo").upper()
        if modo not in MODI:
            trovati.append(f"{dove}: modo «{cella('modo')}» non valido (C, R, P, V, E o N)")
            continue
        if not ha_file_riga(cella("fonte")):
            trovati.append(f"{dove}: manca file:riga nella colonna Sorgente")
        if modo == "C":
            licenza = cella("licenza").strip("`")
            if licenza in VUOTI:
                trovati.append(f"{dove}: riga C senza licenza")
            elif not LICENZA_NOTA.match(licenza):
                trovati.append(f"{dove}: riga C con licenza non riconosciuta «{licenza}»")
        if modo == "N" and cella("note") in VUOTI:
            trovati.append(f"{dove}: «nessun pezzo utile» senza motivo")
    if righe == 0:
        trovati.append("nessuna riga di tabella da controllare")
    return trovati


def main(argv: list[str] | None = None) -> int:
    percorsi = list(sys.argv[1:] if argv is None else argv)
    if not percorsi:
        print("Uso: verifica_riuso.py <documento.md> [...]", file=sys.stderr)
        return 1
    esito = 0
    for percorso in percorsi:
        file = pathlib.Path(percorso)
        if not file.is_file():
            print(f"{percorso}: file non trovato", file=sys.stderr)
            esito = 1
            continue
        for p in problemi(file.read_text(encoding="utf-8")):
            print(f"{percorso}: {p}", file=sys.stderr)
            esito = 1
    return esito


if __name__ == "__main__":
    raise SystemExit(main())
