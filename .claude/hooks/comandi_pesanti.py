"""Comandi pesanti che in locale non servono: mypy, suite completa, ricerche sul disco, stampe di file grandi.

Usato da `bash_guard.py` (caricato per percorso). Il comando si divide in segmenti (`;`, `&&`, `||`, `|`, a capo)
rispettando le virgolette; gli heredoc non contano. Di ogni segmento conta il programma, dopo assegnazioni e
involucri (`timeout 600`, `env`, `nice`, `uv run`…) e con il percorso completo ridotto al nome. `bash -c '…'` e
`pwsh -Command '…'` si controllano dentro. Il testo tra virgolette passato a un altro programma (`gh pr create
--body "… mypy …"`, `grep mypy`) non è un comando.
Permessi: pytest o unittest su al massimo MAX_FILE_TEST file indicati, ruff, git. La CI non usa hook.
"""

from __future__ import annotations

import os
import re

MAX_FILE_TEST = 3
MAX_STAMPA = 30_000  # byte: sopra, un file si legge a pezzi
MYPY = "mypy in locale: lo esegue la CI (controlli `quality`); l'esito si legge con scripts/rossi-ci.sh <pr>"
SUITE = (
    "suite completa in locale: la esegue la CI. Qui solo i file di test toccati, al massimo "
    f"{MAX_FILE_TEST}: python -m pytest tests/test_<nome>.py -q"
)
DISCO = "ricerca su tutto il disco o la home: usa Grep/Glob nel repo o una cartella precisa"
STAMPA = (
    "stampa intera di {nome} ({kb} KB, sopra 30 KB): leggi solo le righe utili (Read con offset/limit, "
    "sed -n A,Bp, grep -n) o metti il comando in pipe (| head -40)"
)

_HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)(\w+)\1")
_PYTHON = re.compile(r"^(?:python(?:3(?:\.\d+)?)?w?|py)$")
_INVOLUCRI = {
    "timeout",
    "env",
    "nice",
    "nohup",
    "time",
    "command",
    "exec",
    "stdbuf",
    "ionice",
    "uvx",
}
_CON_VALORE = {"-k", "-s", "--kill-after", "--signal", "-n", "-u", "-C"}
_ESECUTORI = {("uv", "run"), ("poetry", "run"), ("pipx", "run"), ("pdm", "run"), ("hatch", "run")}
_SHELL = {"bash", "sh", "zsh", "pwsh", "powershell"}
_PYTEST_VALORE = {
    "-k", "-m", "-p", "-c", "-o", "-W", "-n", "-r", "--deselect", "--ignore", "--ignore-glob", "--rootdir",
    "--basetemp", "--tb", "--maxfail", "--timeout", "--junitxml", "--durations", "--confcutdir",
}  # fmt: skip
_MODULI_MYPY = {"mypy", "dmypy", "mypy.dmypy", "scripts.mypy_baseline"}
_STAMPE = {"cat", "type", "get-content", "gc", "bat", "more", "less"}
_PARZIALE = re.compile(r"^-(?:totalcount|head|tail|first|last)$", re.I)
_SOLO_CHIUSURA = {"git", "gh", "cd", "tail", "head"}


def _senza_heredoc(command: str) -> str:
    kept, end = [], ""
    for line in command.split("\n"):
        if end:
            if line.strip() == end:
                end = ""
            continue
        found = _HEREDOC.search(line)
        if found:
            end = found.group(2)
        kept.append(line)
    return "\n".join(kept)


def segmenti(command: str) -> list[tuple[list[str], str]]:
    """Parole di ogni segmento (virgolette tolte) e l'operatore che lo chiude («|», «||», «&&», «;»…)."""
    testo = _senza_heredoc(command).replace("\\\n", " ")
    segs: list[tuple[list[str], str]] = []
    parole: list[str] = []
    tok: str | None = None
    quote = ""
    for i, ch in enumerate(testo):
        prima, dopo = testo[i - 1 : i], testo[i + 1 : i + 2]
        if quote:
            if ch == quote:
                quote = ""
            else:
                tok = (tok or "") + ch
        elif ch in "'\"":
            quote, tok = ch, tok or ""
        elif (ch == "&" and (prima in "<>" and prima or dopo == ">")) or (
            ch in "{}" and tok is not None
        ):
            tok = (
                tok or ""
            ) + ch  # redirezioni (`2>&1`, `>&2`, `<&3`, `&>`) e `stash@{0}`, `${HOME}`
        elif ch in ";&|\n(){}":
            if tok is not None:
                parole.append(tok)
                tok = None
            if parole:
                segs.append((parole, ch))
                parole = []
            elif segs and segs[-1][1] == ch:
                segs[-1] = (segs[-1][0], ch * 2)
        elif ch.isspace():
            if tok is not None:
                parole.append(tok)
                tok = None
        else:
            tok = (tok or "") + ch
    if tok is not None:
        parole.append(tok)
    if parole:
        segs.append((parole, ""))
    return segs


def nome(parola: str) -> str:
    base = re.split(r"[\\/]", parola)[-1].lower()
    return base[:-4] if base.endswith(".exe") else base


def programma(parole: list[str]) -> list[str]:
    """Le parole dal programma vero in poi: via assegnazioni, `&` di PowerShell e involucri."""
    i = 0
    while i < len(parole):
        w, n = parole[i], nome(parole[i])
        if re.match(r"^[A-Za-z_]\w*=", w):
            i += 1
        elif n in _INVOLUCRI:
            i += 1
            while i < len(parole) and parole[i].startswith("-"):
                i += 2 if parole[i] in _CON_VALORE else 1
            if n == "timeout" and i < len(parole) and re.match(r"^\d", parole[i]):
                i += 1
        elif i + 1 < len(parole) and (n, parole[i + 1]) in _ESECUTORI:
            i += 2
        else:
            break
    return parole[i:]


def _argomenti(args: list[str]) -> list[str]:
    """Gli argomenti prima di una redirezione (`> file`, `2>`, `<<EOF`)."""
    fuori = []
    for a in args:
        if "<" in a or ">" in a:
            break
        fuori.append(a)
    return fuori


def _pytest(args: list[str]) -> str | None:
    file, i, args = 0, 0, _argomenti(args)
    while i < len(args):
        a = args[i]
        if a.startswith("-"):
            i += 2 if a in _PYTEST_VALORE else 1
            continue
        bersaglio = a.split("::")[0]
        if any(c in bersaglio for c in "*?[") or not bersaglio.endswith(".py"):
            return SUITE
        file, i = file + 1, i + 1
    return SUITE if file == 0 or file > MAX_FILE_TEST else None


def _unittest(args: list[str]) -> str | None:
    moduli = [a for a in _argomenti(args) if not a.startswith("-")]
    if not moduli or "discover" in moduli or len(moduli) > MAX_FILE_TEST:
        return SUITE
    return None


def _python(args: list[str]) -> str | None:
    i = 0
    while i < len(args):
        a = args[i]
        if re.match(r"^-[A-Za-z]*m$", a):
            modulo, resto = (args[i + 1] if i + 1 < len(args) else ""), args[i + 2 :]
            if modulo in _MODULI_MYPY:
                return MYPY
            if modulo == "scripts.quality_gate":
                return SUITE
            if modulo in ("pytest", "py.test"):
                return _pytest(resto)
            return _unittest(resto) if modulo == "unittest" else None
        if a == "-c":
            return None
        if a in ("-X", "-W"):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        script = nome(a)
        if script == "mypy_baseline.py":
            return MYPY
        return SUITE if script == "quality_gate.py" else None
    return None


def _assoluto(path: str, cwd: str | None) -> str | None:
    """Percorso assoluto in forma `C:/x` o `/x`, senza `/` finale (la radice è ""); None se non si sa."""
    p = path.strip()
    if not p:
        return None
    if re.fullmatch(r"~[\\/]?|\$HOME[\\/]?|\$\{HOME\}[\\/]?|\$env:USERPROFILE[\\/]?", p, re.I):
        p = os.path.expanduser("~")
    elif p.startswith("~"):
        p = os.path.expanduser(p)
    p = re.sub(r"^/([a-zA-Z])(?=/|$)", r"\1:", p.replace("\\", "/"))
    if not re.match(r"^(?:[A-Za-z]:|/)", p):
        base = _assoluto(cwd, None) if cwd else None
        if base is None:
            return None
        p = base + "/" + p
    return os.path.normpath(p).replace("\\", "/").rstrip("/")


def _radice_o_home(path: str, cwd: str | None) -> bool:
    p = _assoluto(path, cwd)
    if p is None:
        return False
    home = _assoluto(os.path.expanduser("~"), None) or "/"
    return (
        re.fullmatch(r"(?:[A-Za-z]:)?", p) is not None
        or p.lower() == home.lower()
        or re.fullmatch(r"(?:[A-Za-z]:)?/(?:Users|home)/[^/]+", p, re.I) is not None
    )


def _ricerca(n: str, args: list[str], cwd: str) -> str | None:
    args = _argomenti(args)
    if n == "find":
        percorsi = []
        for a in args:
            if a.startswith(("-", "!")):
                break
            percorsi.append(a)
    elif any(re.fullmatch(r"-r(?:ecurse)?", a, re.I) for a in args):
        percorsi = [a for a in args if not a.startswith("-")]
    else:
        return None
    return DISCO if any(_radice_o_home(p, cwd) for p in percorsi or ["."]) else None


def _stampa(args: list[str], cwd: str, operatore: str) -> str | None:
    args = _argomenti(args)
    if operatore == "|" or any(_PARZIALE.match(a) for a in args):
        return None
    for a in args:
        if a.startswith("-"):
            continue
        p = _assoluto(a, cwd)
        try:
            dimensione = os.path.getsize(p) if p and os.path.isfile(p) else 0
        except OSError:
            dimensione = 0
        if dimensione > MAX_STAMPA:
            return STAMPA.format(nome=os.path.basename(p), kb=dimensione // 1000)
    return None


def problemi(command: str, cwd: str = "") -> list[str]:
    trovati: list[str] = []
    for parole, operatore in segmenti(command):
        cmd = programma(parole)
        if not cmd:
            continue
        n, args = nome(cmd[0]), cmd[1:]
        if n in ("cd", "set-location", "pushd", "sl") and args:
            nuova = _assoluto(args[-1], cwd)
            cwd = cwd if nuova is None else (nuova or "/")
            continue
        if n in _SHELL:
            for i, a in enumerate(args[:-1]):
                if a.lower() in ("-c", "-command"):
                    trovati += problemi(args[i + 1], cwd)
                    break
            continue
        if n in ("mypy", "dmypy"):
            trovato = MYPY
        elif n in ("pytest", "py.test"):
            trovato = _pytest(args)
        elif n in ("tox", "nox"):
            trovato = SUITE
        elif _PYTHON.match(n):
            trovato = _python(args)
        elif n in _STAMPE:
            trovato = _stampa(args, cwd, operatore)
        else:
            trovato = (
                _ricerca(n, args, cwd)
                if n in ("find", "get-childitem", "gci", "dir", "ls")
                else None
            )
        if trovato and trovato not in trovati:
            trovati.append(trovato)
    return trovati


def solo_chiusura(command: str) -> bool:
    """Vero se ogni segmento è git, gh, cd, tail, head o scripts/commit.sh: i comandi per chiudere una tappa."""
    for parole, _ in segmenti(command):
        cmd = programma(parole)
        if not cmd:
            continue
        n = nome(cmd[0])
        if n == "bash" and len(cmd) > 1:
            n = nome(cmd[1])
        if n not in _SOLO_CHIUSURA and n != "commit.sh":
            return False
    return True
