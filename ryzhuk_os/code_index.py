"""L'indice semantico del codice del progetto.

Un agente vede solo la finestra di contesto, non il progetto. Qui il progetto
viene letto una volta, spezzato in simboli (funzioni, classi, import) e reso
cercabile per nome e per significato. Niente rete, niente chiavi: i simboli si
estraggono a espressioni regolari e i vettori sono quelli deterministici di
`embeddings` (agganciabili a un modello vero, se un giorno lo vorrai).

L'indice vive in memoria: si ricostruisce quando la cartella cambia, e si
aggiorna un file alla volta quando e' il `Watcher` a dirlo.
"""

from __future__ import annotations

import re
import threading
from pathlib import Path

from . import embeddings

SIMILARITY_FLOOR = 0.05
MAX_SYMBOLS = 20000  # oltre, l'indice si ferma per non crescere senza fine
MAX_SNIPPET = 200  # caratteri di una firma riportata nei risultati


def _names(group: str) -> list[str]:
    """`os, sys` o `pippo as p` diventano una lista di nomi puliti."""
    return [p.split()[0].strip() for p in re.split(r"[,]", group or "") if p.strip()]


# Le regole per estrarre i simboli, per estensione: coppie (tipo, espressione).
_RULES: dict[str, list[tuple[str, re.Pattern]]] = {
    ".py": [
        ("funzione", re.compile(r"^\s*(?:async\s+)?def\s+(\w+)", re.M)),
        ("classe", re.compile(r"^\s*class\s+(\w+)", re.M)),
        ("import", re.compile(r"^\s*(?:from\s+[\w.]+\s+)?import\s+([\w\s,]+)", re.M)),
    ],
    ".js": [
        (
            "funzione",
            re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+(\w+)", re.M),
        ),
        ("classe", re.compile(r"^\s*(?:export\s+)?class\s+(\w+)", re.M)),
        ("variabile", re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+(\w+)", re.M)),
    ],
    ".ts": [
        (
            "funzione",
            re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+(\w+)", re.M),
        ),
        (
            "classe",
            re.compile(r"^\s*(?:export\s+)?(?:abstract\s+)?class\s+(\w+)", re.M),
        ),
        ("variabile", re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+(\w+)", re.M)),
        ("interfaccia", re.compile(r"^\s*(?:export\s+)?interface\s+(\w+)", re.M)),
        ("tipo", re.compile(r"^\s*(?:export\s+)?type\s+(\w+)", re.M)),
    ],
    ".go": [
        ("funzione", re.compile(r"^\s*func\s+(\w+)", re.M)),
        ("tipo", re.compile(r"^\s*type\s+(\w+)", re.M)),
    ],
    ".rs": [
        ("funzione", re.compile(r"^\s*(?:pub\s+)?fn\s+(\w+)", re.M)),
        ("struttura", re.compile(r"^\s*(?:pub\s+)?struct\s+(\w+)", re.M)),
        ("tipo", re.compile(r"^\s*(?:pub\s+)?(?:enum|trait|type)\s+(\w+)", re.M)),
    ],
    ".sh": [("funzione", re.compile(r"^\s*(\w+)\(\)\s*\{", re.M))],
    ".rb": [
        ("funzione", re.compile(r"^\s*def\s+(\w+)", re.M)),
        ("classe", re.compile(r"^\s*class\s+(\w+)", re.M)),
    ],
    ".java": [
        (
            "metodo",
            re.compile(
                r"^\s*(?:public|private|protected|static|final|\s)*"
                r"[\w<>\[\],\s]+\s+(\w+)\s*\([^)]*\)\s*\{",
                re.M,
            ),
        ),
        (
            "classe",
            re.compile(
                r"^\s*(?:public|private|protected|final|\s)*class\s+(\w+)", re.M
            ),
        ),
    ],
}


def _rules_for(path: str) -> list[tuple[str, re.Pattern]]:
    suffix = Path(path).suffix.lower()
    if suffix in (".jsx", ".mjs", ".cjs"):
        suffix = ".js"
    if suffix in (".tsx", ".mts", ".cts"):
        suffix = ".ts"
    return _RULES.get(suffix) or []


def extract_symbols(path: str, text: str) -> list[dict]:
    """I simboli di un file: nome, tipo, riga e firma, nell'ordine in cui stanno."""
    rules = _rules_for(path)
    if not rules:
        return []
    lines = (text or "").splitlines()
    found: list[dict] = []
    for kind, pattern in rules:
        for match in pattern.finditer(text or ""):
            line_no = text[: match.start()].count("\n") + 1
            snippet = lines[line_no - 1].strip() if 0 < line_no <= len(lines) else ""
            for name in _names(match.group(1)):
                found.append(
                    {
                        "name": name,
                        "kind": kind,
                        "line": line_no,
                        "snippet": snippet[:MAX_SNIPPET],
                    }
                )
    return found


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9_]+", (text or "").lower()) if len(w) > 2}


class CodeIndex:
    """I simboli del progetto, cercabili per nome e per significato."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._symbols: dict[str, dict] = {}  # chiave -> record (con vettore)
        # nome minuscolo -> definizioni
        self._by_name: dict[str, list[dict]] = {}
        self._count = 0

    # -- costruzione -------------------------------------------------------

    def index_file(self, path: str, text: str) -> None:
        """Aggiunge (o sostituisce) i simboli di un file."""
        symbols = extract_symbols(path, text)
        with self._lock:
            self._forget(path)
            for symbol in symbols:
                if self._count >= MAX_SYMBOLS:
                    return
                key = f"{path}:{symbol['line']}:{symbol['name']}"
                record = {
                    **symbol,
                    "path": path,
                    "vector": embeddings.embed(symbol["snippet"]) or [],
                }
                self._symbols[key] = record
                self._by_name.setdefault(symbol["name"].lower(), []).append(record)
                self._count += 1

    def forget(self, path: str) -> None:
        with self._lock:
            self._forget(path)

    def _forget(self, path: str) -> None:
        prefix = path + ":"
        for key in [k for k in self._symbols if k.startswith(prefix)]:
            record = self._symbols.pop(key)
            self._count -= 1
            by_name = self._by_name.get(record["name"].lower())
            if by_name:
                by_name[:] = [r for r in by_name if r is not record]

    def __len__(self) -> int:
        return self._count

    # -- interrogazione ----------------------------------------------------

    def definitions(self, name: str) -> list[dict]:
        """Dove un simbolo e' definito, per nome esatto o che lo contiene."""
        wanted = (name or "").strip().lower()
        if not wanted:
            return []
        with self._lock:
            exact = list(self._by_name.get(wanted, []))
            fuzzy = [
                record
                for key, records in self._by_name.items()
                for record in records
                if wanted in key and key != wanted
            ]
        return [self._public(r) for r in exact] + [self._public(r) for r in fuzzy][:20]

    def symbols(self, prefix: str, limit: int = 20) -> list[dict]:
        """I nomi che cominciano con un prefisso, senza doppioni."""
        wanted = (prefix or "").strip().lower()
        if not wanted:
            return []
        with self._lock:
            names = sorted(n for n in self._by_name if n.startswith(wanted))
        seen: set[str] = set()
        out = []
        for name in names:
            if name in seen:
                continue
            seen.add(name)
            first = self._by_name[name][0]
            out.append(
                {
                    "name": first["name"],
                    "kind": first["kind"],
                    "path": first["path"],
                    "line": first["line"],
                }
            )
            if len(out) >= limit:
                break
        return out

    def search(self, query: str, k: int = 5, mode: str = "ibrida") -> list[dict]:
        """I simboli piu' pertinenti, per parole, per vettore, o per tutti e due."""
        query = (query or "").strip()
        if not query:
            return []
        by_word = self._keyword(query, 20)
        if mode == "parole":
            return [
                self._public(record, round(score, 4)) for record, score in by_word[:k]
            ]
        by_vector = self._semantic(query, 20)
        if mode == "vettore":
            return [
                self._public(record, round(score, 4)) for record, score in by_vector[:k]
            ]
        word_max = max((h[1] for h in by_word), default=0)
        vector_max = max((h[1] for h in by_vector), default=0)
        merged: dict[str, tuple[dict, float]] = {}
        for record, score in by_word:
            merged[record["path"]] = (record, (score / word_max) if word_max else 0)
        for record, score in by_vector:
            norm = (score / vector_max) if vector_max else 0
            entry = merged.get(record["path"])
            merged[record["path"]] = (
                (entry[0], entry[1] + norm) if entry else (record, norm)
            )
        ranked = sorted(merged.values(), key=lambda pair: -pair[1])
        return [self._public(record, round(score, 4)) for record, score in ranked[:k]]

    def context_for(self, query: str, k: int = 5) -> str:
        """Il blocco di codice da aggiungere al prompt, o stringa vuota."""
        hits = self.search(query, max(k * 2, 10))
        if not hits:
            return ""
        lines = ["CODICE (simboli rilevanti del progetto, in ordine di rilevanza):"]
        for hit in hits:
            lines.append(
                f"- [{hit['path']}:{hit['line']}] {hit['kind']} {hit['name']}"
                f" :: {hit['snippet'][:160]}"
            )
        return "\n".join(lines)

    # -- interni -----------------------------------------------------------

    def _keyword(self, query: str, k: int) -> list[tuple[dict, float]]:
        wanted = _words(query)
        if not wanted:
            return []
        scored: list[tuple[dict, float]] = []
        with self._lock:
            for record in self._symbols.values():
                name = record["name"].lower()
                text = (record["snippet"] or "").lower()
                score = 0.0
                if name in wanted or any(w in name for w in wanted):
                    score += 2.0
                score += sum(1 for w in wanted if w in text)
                if score > 0:
                    scored.append((record, score))
        scored.sort(key=lambda pair: -pair[1])
        return scored[:k]

    def _semantic(self, query: str, k: int) -> list[tuple[dict, float]]:
        vector = embeddings.embed(query)
        if not vector:
            return []
        scored: list[tuple[dict, float]] = []
        with self._lock:
            for record in self._symbols.values():
                if not record["vector"]:
                    continue
                similarity = embeddings.cosine(vector, record["vector"])
                if similarity >= SIMILARITY_FLOOR:
                    scored.append((record, similarity))
        scored.sort(key=lambda pair: -pair[1])
        return scored[:k]

    @staticmethod
    def _public(record: dict, score: float | None = None) -> dict:
        out = {
            "path": record["path"],
            "name": record["name"],
            "kind": record["kind"],
            "line": record["line"],
            "snippet": record["snippet"],
        }
        if score is not None:
            out["score"] = score
        return out
