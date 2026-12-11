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


SERIOUS = ("Grave", "Critico")
NO_CHECK = "nessun controllo"
# solo i nomi dopo «Controllo:» contano come controllo; «Nessun controllo» vuole il motivo dopo
_MARKER = re.compile(r"(?<!Nessun )\bControllo:")
_NO_CHECK_REASON = re.compile(r"nessun controllo\W+\w+\W+\w+", re.I)  # almeno due parole di motivo
CONTROL_DIRS = ("tests", "scripts", ".claude/hooks", ".githooks")
# un test (`test_x`, `test_x.py`, `x.py::test_y`), un file `.py`/`.sh`/`.ps1`, l'hook `pre-push`, con o senza cartella
_CITED = re.compile(
    r"(?<![\w/.-])((?:[\w.-]+/)*(?:[\w-]+\.(?:py|sh|ps1)(?:::\w+)?|test_\w+|pre-push))(?![\w/-])"
)


def _test_defined(name: str, root: Path, files: list[Path] | None = None) -> bool:
    pattern = re.compile(rf"^\s*(?:(?:async\s+)?def|class) {re.escape(name)}\b", re.M)
    paths = files if files is not None else sorted((root / "tests").rglob("*.py"))
    return any(p.is_file() and pattern.search(p.read_text(encoding="utf-8")) for p in paths)


# chi lancia gli script da solo: uno script di scripts/ conta come controllo solo se uno di questi lo nomina
RUNNERS = (
    ".githooks/pre-push",
    "scripts/quality_gate.py",
    ".claude/settings.json",
    ".github/workflows",
)


def _runners_text(root: Path) -> str:
    parts = []
    for name in RUNNERS:
        path = root / name
        files = sorted(path.rglob("*.y*ml")) if path.is_dir() else [path]
        parts += [f.read_text(encoding="utf-8") for f in files if f.is_file()]
    return "\n".join(parts)


def _is_control(path: Path, root: Path) -> bool:
    """Un test, un hook, o uno script che gira da solo (pre-push, quality_gate, hook di Claude Code, CI)."""
    rel = path.relative_to(root).as_posix()
    if rel.startswith(("tests/", ".githooks/", ".claude/hooks/")):
        return True
    if rel.startswith("scripts/"):
        return re.search(rf"(?<![\w-]){re.escape(path.name)}\b", _runners_text(root)) is not None
    return False


def _resolve(token: str, root: Path) -> tuple[bool, bool]:
    """(esiste, è un controllo) per un nome citato nella regola."""
    name, _, func = token.partition("::")
    if "." in name or "/" in name or not name.startswith("test_"):
        if "/" in name:
            found = [root / name] if (root / name).exists() else []
        else:
            found = [p for d in CONTROL_DIRS for p in (root / d).rglob(name)]
            if (
                not found
            ):  # un modulo del progetto citato come contesto: esiste, ma non è un controllo
                return any((root / "ryzhuk_os").rglob(name)), False
        if not found:
            return False, False
        control = any(_is_control(p, root) for p in found)
        return (not func or _test_defined(func, root, found)), control
    return _test_defined(name, root), True  # funzione di test: `test_x`


def _entry_id(path: Path, number: str) -> str:
    return f"{path.stem} {number}"


def check_controls(paths: list[Path], root: Path = FOLDER.parents[1]) -> list[str]:
    """Le voci Grave e Critico citano nella Regola, dopo «Controllo:», un test, uno script o un hook che esiste nel
    repo, oppure dicono «Nessun controllo» col motivo e sono riportate in AGENTS.md (come «errori-s20 6»). Ogni nome
    citato, anche prima di «Controllo:», deve esistere."""
    agents_path = root / "AGENTS.md"
    agents = agents_path.read_text(encoding="utf-8") if agents_path.exists() else ""
    problems = []
    for path in paths:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip().startswith("|"):
                continue
            cols = cells(line)
            if len(cols) != len(COLUMNS) or cols[2] not in SERIOUS:
                continue
            rule, where = cols[4], f"{path}:{n}"
            marker = _MARKER.search(rule)
            declared = set(_CITED.findall(rule[marker.end() :])) if marker else set()
            controls = 0
            for token in dict.fromkeys(_CITED.findall(rule)):
                exists, control = _resolve(token, root)
                if not exists:
                    problems.append(f"{where}: «{token}» citato nella regola non esiste nel repo")
                controls += exists and control and token in declared
            entry = _entry_id(path, cols[0])
            if NO_CHECK in rule.lower():
                if not _NO_CHECK_REASON.search(rule):
                    problems.append(f"{where}: «Nessun controllo» senza motivo (scrivi perché)")
                elif not re.search(rf"(?<![\w-]){re.escape(entry)}(?!\d)", agents):
                    problems.append(
                        f"{where}: «Nessun controllo» ma la voce non è in AGENTS.md (scrivi «{entry}»)"
                    )
            elif not controls:
                problems.append(
                    f"{where}: voce {cols[2]} senza controllo: dopo «Controllo:» cita un test, un hook o uno "
                    f"script che gira da solo ({', '.join(CONTROL_DIRS)}) oppure scrivi «Nessun controllo» col "
                    "motivo e riportala in AGENTS.md"
                )
    return problems


def main(folder: Path = FOLDER) -> int:
    problems = check(registry_files(folder)) + check_controls(
        registry_files(folder), folder.parents[1]
    )
    sys.stderr.writelines(p + "\n" for p in problems)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
