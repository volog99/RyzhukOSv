"""I @-mentions di file e simboli nel messaggio.

Quando l'operatore scrive `@file:ryzhuk_os/hub.py` o `@symbol:leggi_file`,
il modello non deve indovinare cosa c'e' dentro: il contenuto viene letto
qui e aggiunto al contesto, come se l'operatore lo avesse incollato di suo
pugno. Il picker scrive la sintassi per lui; qui la si riconosce e la si
scioglie.

I simboli vengono dall'indice del codice (Fase 2), i file dalla lettura del
pannello. Niente di nuovo da installare: solo indirizzi gia' esistenti.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import code_index
from . import files as project_files

FILE_RE = re.compile(r"@file:(\S+)")
SYMBOL_RE = re.compile(r"@symbol:([\w'\-]+)")

MAX_FILE_CHARS = 8000  # un file citato non puo' inondare la finestra
MAX_SYMBOL_CHARS = 3000  # idem per le firme dei simboli
CANDIDATES = 8  # voci del picker per ciascun tipo


def _clean_path(raw: str) -> str:
    # Solo le parentesi in apertura a sinistra: il punto iniziale di `.env` resta.
    return (raw or "").strip().lstrip("([{'\"").rstrip(".,;:!?)]}'\"")


def candidates(
    query: str, root: Path, index: code_index.CodeIndex, limit: int = CANDIDATES
) -> dict:
    """File e simboli che corrispondono a `query`, per il picker."""
    query = (query or "").strip()
    if not query:
        return {"files": [], "symbols": []}
    wanted = query.lower()
    files: list[dict] = []
    try:
        for entry in project_files.tree(root):
            if entry.get("dir"):
                continue
            path = entry["path"]
            if wanted in path.lower() or wanted in entry["name"].lower():
                files.append({"path": path, "name": entry["name"]})
                if len(files) >= limit:
                    break
    except project_files.FileError:
        pass
    return {"files": files[:limit], "symbols": index.definitions(query)[:limit]}


def resolve(text: str, root: Path, index: code_index.CodeIndex) -> str:
    """Il blocco di contesto per i @-mentions del messaggio, o stringa vuota."""
    parts: list[str] = []
    seen_files: set[str] = set()
    for raw in FILE_RE.findall(text or ""):
        path = _clean_path(raw)
        if not path or path in seen_files:
            continue
        seen_files.add(path)
        try:
            data = project_files.read_for_model(root, path)
        except project_files.Reserved:
            parts.append(f"FILE {path}: {project_files.RISERVATO}")
            continue
        except project_files.FileError:
            parts.append(f"FILE {path}: non leggibile")
            continue
        if data.get("binary"):
            parts.append(f"FILE {path}: binario, non riportato")
            continue
        body = data.get("text") or ""
        if len(body) > MAX_FILE_CHARS:
            body = body[:MAX_FILE_CHARS] + "\n[...]"
        parts.append(f"FILE {path}:\n{body}")
    seen_symbols: set[str] = set()
    for raw in SYMBOL_RE.findall(text or ""):
        name = raw.strip("'-")
        if not name or name in seen_symbols:
            continue
        seen_symbols.add(name)
        hits = index.definitions(name)
        if not hits:
            parts.append(f"SIMBOLO {name}: non trovato")
            continue
        block = "\n".join(
            f"- [{hit['path']}:{hit['line']}] {hit['kind']} {hit['name']} :: {hit['snippet'][:200]}"
            for hit in hits[:5]
        )
        if len(block) > MAX_SYMBOL_CHARS:
            block = block[:MAX_SYMBOL_CHARS] + "\n[...]"
        parts.append(f"SIMBOLO {name}:\n{block}")
    if not parts:
        return ""
    return "RIFERIMENTI CITATI (@-mentions):\n" + "\n\n".join(parts)
