#!/usr/bin/env python3
"""Hook PreToolUse su Bash e PowerShell: ferma i comandi che rompono il flusso di lavoro.

Adattato da SearchJob/.claude/hooks/bash_guard.py (progetto dello stesso autore), ridotto alle regole generali.
Uscita 2 = comando bloccato, il motivo va all'assistente. Qualunque problema dell'hook stesso lascia passare.
Il testo tra virgolette e negli heredoc non conta come comando.
Vale solo in Claude Code: con un altro assistente le stesse regole si seguono a mano.

Regole:
- `gh pr merge` o `gh api .../merge` a mano: si unisce solo con `scripts/unisci-tappa.sh <n>`;
- `gh pr checks --watch`: si aspetta con `scripts/attendi-ci.sh <n>` in background;
- `--no-verify`: l'hook pre-push non si salta;
- una bozza di PR in un file (`pr.md`, `pr-<tappa>.md`): il testo va nella descrizione della PR;
- giunzioni o collegamenti simbolici dentro `.claude/worktrees/` (anche in PowerShell): la pulizia di un worktree
  cancellerebbe anche la cartella collegata;
- comandi pesanti (anche in PowerShell, regole in `comandi_pesanti.py`): mypy, suite completa, `find` sulla radice
  del disco o sulla home, stampa intera di un file sopra 30 KB;
- solo nei subagent (`limiti_agente.py`): avviso da 100 turni o 85k di contesto; da 120 turni o 100k restano
  permessi solo git, gh e scripts/commit.sh, per chiudere.

Regola gemella (hook `ask_guard.py`, su AskUserQuestion): niente AskUserQuestion, blocca la sessione e il timer
dell'ora. La domanda va in chat con opzioni numerate, la consigliata per prima, poi un CronCreate una tantum a +1 ora.
"""

import importlib.util
import json
import re
import sys
from pathlib import Path


def _carica(nome: str):
    """Modulo vicino caricato per percorso (con `-I` la cartella dell'hook non è negli import); None se è guasto,
    così le regole di questo file restano attive."""
    try:
        spec = importlib.util.spec_from_file_location(nome, Path(__file__).with_name(f"{nome}.py"))
        assert spec and spec.loader
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        return modulo
    except Exception:
        return None


pesanti = _carica("comandi_pesanti")
limiti = _carica("limiti_agente")
_HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)(\w+)\1")
_QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
_WORKTREE = re.compile(r"\.claude[\\/]+worktrees\b")
_LINK = re.compile(
    r"\b(?:New-Item|ni)\b[^;|\n]*?-(?:Item)?Type[\s:]+['\"]?(?:Junction|SymbolicLink)\b"
    r"|\bmklink(?:\.exe)?\s+/+[JD]\b"
    r"|(?:^|[\s;&|(])ln(?:\s+-\S+)*?\s+(?:-[a-zA-Z]*s[a-zA-Z]*|--symbolic)(?=\s|$)",
    re.I,
)
_RULES = [
    (
        re.compile(r"(?:^|[\s;&|(])gh(?:\s+-{1,2}\S+(?:\s+[^-\s]\S*)?)*\s+pr\s+merge\b"),
        "unione a mano: usa scripts/unisci-tappa.sh <n> (controlla CI e controlli prima di unire)",
    ),
    (
        re.compile(r"(?:^|[\s;&|(])gh\s+api\b[^;&|\n]*/merge\b"),
        "unione via API: usa scripts/unisci-tappa.sh <n>",
    ),
    (
        re.compile(r"\bgh\s+pr\s+checks\b[^;&|\n]*--watch\b"),
        "attesa in primo piano: usa scripts/attendi-ci.sh <n> in background",
    ),
    (
        re.compile(r"(?:^|\s)--no-verify\b"),
        "l'hook pre-push non si salta: correggi il rosso e riprova",
    ),
    (
        re.compile(r"(?:^|[\s/\\=<>'\"])pr(?:-[\w.-]+)?\.md\b"),
        "bozza di PR in un file (pr.md, pr-<tappa>.md): il testo va nella descrizione della PR (`gh pr create --body-file -`)",
    ),
]
LINK_PROBLEM = (
    "giunzione o collegamento simbolico dentro .claude/worktrees: la pulizia del worktree cancellerebbe "
    "anche la cartella collegata"
)


def structure(command: str) -> str:
    """Il comando senza corpi degli heredoc e senza testo tra virgolette."""
    lines = command.split("\n")
    kept: list[str] = []
    end = ""
    for line in lines:
        if end:
            if line.strip() == end:
                end = ""
            continue
        found = _HEREDOC.search(line)
        if found:
            end = found.group(2)
        kept.append(line)
    return _QUOTED.sub("''", "\n".join(kept))


def links_in_worktree(command: str, cwd: str = "") -> bool:
    if not _WORKTREE.search(cwd) and not _WORKTREE.search(command):
        return False
    return bool(_LINK.search(command))


def problems(command: str, cwd: str = "", shell: str = "Bash") -> list[str]:
    found = [LINK_PROBLEM] if links_in_worktree(command, cwd) else []
    if pesanti is not None:
        found += pesanti.problemi(command, cwd)
    if shell == "PowerShell":
        return found
    bare = structure(command)
    found += [reason for pattern, reason in _RULES if pattern.search(bare)]
    return found


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        command = payload["tool_input"]["command"]
        cwd = str(payload.get("cwd") or "")
        found = problems(command, cwd, str(payload.get("tool_name") or "Bash"))
    except Exception:  # un guasto dell'hook non ferma il lavoro
        return 0
    livello, testo = "", ""
    try:  # un guasto dei limiti spegne solo i limiti, mai le regole sopra (--no-verify, pr-*.md, collegamenti)
        livello, testo = limiti.stato(payload)
        if livello == "chiusura" and not pesanti.solo_chiusura(command):
            found.append(testo)
    except Exception:
        livello = ""
    if not found:
        if livello == "avviso":
            sys.stdout.write(limiti.avviso_json(testo))
        return 0
    sys.stderr.write("Comando fermato:\n- " + "\n- ".join(found) + "\n")
    return 2


if __name__ == "__main__":
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
