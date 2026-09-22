"""Regole scritte accanto al codice, che valgono solo per i loro percorsi.

Il progetto ha le sue regole globali (`data/regole.md`). Ma certe cose
valgono solo in una cartella: come si nomina una rotta, come si scrive un
test, cosa non si tocca in `agenthub/`. Quelle stanno in un `regole.md`
nella cartella stessa e vengono date all'agente solo quando la tocca.

Quando il messaggio cita un file o una cartella — per @-mention o nel testo —
si risale la catena delle cartelle e si raccolgono i `regole.md` incontrati,
dal piu' vicino al piu' lontano. Niente da installare: e' markdown su disco.
"""

from __future__ import annotations

import re
from pathlib import Path

RULES_NAME = "regole.md"
MAX_DEPTH = 6        # cartelle risalite per ogni percorso citato
TOTAL_LIMIT = 4000   # caratteri di regole per-percorso per turno

MENTION_FILE_RE = re.compile(r"@file:(\S+)")
FILE_RE = re.compile(r"[\w./-]+\.(?:py|html|md|txt|cmd|js|ts|jsx|tsx|go|rs|rb|java|sh)\b")
DIR_RE = re.compile(r"(?<!\w)[\w-]+(?:/[\w-]+)+(?![\w.])")


def _clean(raw: str) -> str:
    return (raw or "").strip().strip(".,;:!?()[]{}'\"").replace("\\", "/").lstrip("/")


def paths_in(text: str) -> list[str]:
    """I percorsi citati nel messaggio, senza doppioni, nell'ordine in cui stanno."""
    out: list[str] = []
    seen: set[str] = set()
    groups = [
        MENTION_FILE_RE.findall(text or ""),
        [m.group(0) for m in FILE_RE.finditer(text or "")],
        [m.group(0) for m in DIR_RE.finditer(text or "")],
    ]
    for group in groups:
        for raw in group:
            path = _clean(raw)
            if path and path not in seen:
                seen.add(path)
                out.append(path)
    return out


def _dirs_of(target: Path, root: Path) -> list[Path]:
    current = target.parent if target.suffix else target
    out: list[Path] = []
    for _ in range(MAX_DEPTH):
        try:
            current.relative_to(root)
        except ValueError:
            break
        out.append(current)
        if current == root:
            break
        current = current.parent
    return out


def path_rules(text: str, root: Path, limit: int = TOTAL_LIMIT) -> str:
    """Le regole delle cartelle citate, dalla piu' vicina alla piu' lontana."""
    root = Path(root)
    if not root.exists():
        return ""
    blocks: list[str] = []
    seen_files: set[Path] = set()
    for path in paths_in(text):
        target = root / path
        for directory in _dirs_of(target, root):
            rules_file = directory / RULES_NAME
            if rules_file in seen_files or not rules_file.exists():
                continue
            try:
                body = rules_file.read_text(encoding="utf-8").strip()
            except OSError:
                continue
            if not body:
                continue
            seen_files.add(rules_file)
            rel = directory.relative_to(root)
            label = str(rel).replace("\\", "/") if str(rel) != "." else "progetto"
            blocks.append(f"REGOLE PER {label}:\n{body}")
    if not blocks:
        return ""
    return "\n\n".join(blocks)[:limit]
