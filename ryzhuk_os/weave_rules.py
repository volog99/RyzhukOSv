"""Regole di Weave per le transazioni: classi, regimi, protezioni, analisi dei simboli.

SPEC Weave 002 §5 (stesso file), §12 (protezioni), §4.2 (revisione). Sta a parte
da `weave_ibct.py` per tenere i file corti; `weave_ibct` riesporta questi nomi.
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from .weave_claims import EDIT_EXCLUSIVE

# Classi di sovrapposizione. Idea da weave/crates/weave-core/src/v2/classify.rs
# (Apache-2.0), riscritta: NO_OVERLAP e SYMBOL_OVERLAP come li' (§5.1, §5.2); in piu'
# API_OVERLAP per file diversi che cambiano la stessa interfaccia (§16.4).
NO_OVERLAP = "NO_OVERLAP"
SYMBOL_OVERLAP = "SYMBOL_OVERLAP"
API_OVERLAP = "API_OVERLAP"

REGIME_SYMBOLS = "symbols"  # codice analizzabile: un claim per simbolo (§5.1)
REGIME_DOCUMENT = "document"  # testo e SPEC: versione congelata, un autore per volta (§5.4)
REGIME_OPAQUE = "opaque"  # binari, lockfile, ecc.: proprieta' per file (§5.5)
_DOCUMENT_SUFFIXES = (".md", ".txt", ".rst")

# §12: gli agenti non toccano repo di controllo, segreti, permessi, gate e il codice di Weave.
PROTECTED_DIRS = (
    ".git",
    ".github",
    ".githooks",
    ".clinerules",
    ".claude",
    ".cline",
    "data",
    "vault",
)
PROTECTED_FILES = ("permissions.py", "gate.py", "ledger.py", "vault.py", "store.py", ".env")
SENSITIVE_WORDS = ("auth", "payment", "pagament", "migrat", "secret", "security")


class IbctError(ValueError):
    """Transazione non valida o passaggio non permesso (messaggio in italiano)."""


def digest(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def project_revision(files: Mapping[str, str], params: str = "") -> str:
    """Revisione = hash del manifesto canonico (percorso, hash) + parametri (§4.2)."""
    manifest = sorted((str(path), digest(text)) for path, text in files.items())
    return digest(
        json.dumps({"files": manifest, "params": params}, sort_keys=True, ensure_ascii=False)
    )


def _find_function(source: str, name: str) -> tuple[int, int, str]:
    """Righe [inizio, fine) e testo di una funzione top-level (decorator inclusi)."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        raise IbctError("il file non e' Python valido: non si puo' cercare il simbolo") from error
    hits = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    ]
    if len(hits) != 1:
        raise IbctError(f"il simbolo {name!r} non c'e' oppure e' ambiguo")
    node = hits[0]
    first = min([node.lineno] + [d.lineno for d in node.decorator_list]) - 1
    end = node.end_lineno or node.lineno
    lines = source.splitlines(keepends=True)
    return first, end, "".join(lines[first:end])


def symbol_hash(source: str, name: str) -> str:
    return digest(_find_function(source, name)[2])


def file_regime(relative: str) -> str:
    """Regime di collaborazione di un file, dal tipo (§5.1, §5.4, §5.5)."""
    suffix = Path(relative).suffix.lower()
    if suffix == ".py":
        return REGIME_SYMBOLS
    return REGIME_DOCUMENT if suffix in _DOCUMENT_SUFFIXES else REGIME_OPAQUE


def _norm(part: str) -> str:
    """Nome come lo vede il filesystem: Windows ignora punti e spazi finali e i flussi `:x`."""
    return part.split(":")[0].rstrip(". ").lower()


def _protected_parts(parts: list[str]) -> str:
    if any(part in PROTECTED_DIRS for part in parts):
        return "percorso protetto: repo di controllo, dati o regole"
    name = parts[-1] if parts else ""
    if name in PROTECTED_FILES or (name.startswith("weave_") and name.endswith(".py")):
        return "file protetto: permessi, gate, registro, segreti o codice di Weave"
    return ""


def protected_reason(relative: str, root: str | Path | None = None) -> str:
    """Motivo per cui un percorso non si tocca con una patch (vuoto se e' libero).

    Con `root` si controlla anche il percorso risolto (nomi corti 8.3, maiuscole,
    collegamenti): conta il file vero, non come e' scritto.
    """
    text = str(relative).replace("\\", "/")
    reason = _protected_parts([_norm(part) for part in Path(text).parts])
    if reason or root is None:
        return reason
    base = Path(root).resolve()
    try:
        resolved = (base / text).resolve().relative_to(base)
    except (ValueError, OSError):
        return "il percorso esce dal progetto"
    return _protected_parts([_norm(part) for part in resolved.parts])


NETWORK_MODULES = frozenset(
    {"socket", "requests", "urllib", "http", "httpx", "ftplib", "smtplib", "subprocess", "aiohttp"}
)


def policy_gates(tx: Any) -> tuple[str, ...]:
    """Controlli obbligatori (§12.4) decisi dalla policy: percorso e contenuto, non l'agente."""
    gates: set[str] = set()
    if any(word in str(tx.file).lower() for word in SENSITIVE_WORDS):
        gates.add("security:review")
    try:
        tree = ast.parse(tx.payload)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return tuple(sorted(gates))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots = {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            roots = {(node.module or "").split(".")[0]}
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("system", "popen")
        ):
            roots = {"subprocess"}
        else:
            continue
        if roots & NETWORK_MODULES:
            gates.add("security:network")
    return tuple(sorted(gates))


def claim_plan(tx: Any) -> tuple[str, str]:
    """Risorsa e modalita' del claim che serve a una transazione, secondo il regime."""
    if file_regime(tx.file) == REGIME_SYMBOLS:
        return f"symbol:{tx.file}::{tx.symbol}", EDIT_EXCLUSIVE
    return f"file:{tx.file}", EDIT_EXCLUSIVE


def _top_functions(source: str) -> dict[str, ast.AST]:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return {}
    return {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _called(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Name):
                names.add(func.id)
            elif isinstance(func, ast.Attribute):
                names.add(func.attr)
    return names


def _signature(node: ast.AST) -> str:
    returns = getattr(node, "returns", None)
    return ast.dump(node.args) + (ast.dump(returns) if returns else "")  # type: ignore[attr-defined]


def dependency_hashes(source: str, name: str) -> tuple[tuple[str, str], ...]:
    """Hash delle funzioni dello stesso file che il simbolo chiama (i vincoli da cui dipende)."""
    functions = _top_functions(source)
    node = functions.get(name)
    if node is None:
        return ()
    return tuple(
        sorted(
            (callee, symbol_hash(source, callee))
            for callee in _called(node)
            if callee in functions and callee != name
        )
    )


def affected_symbols(source: str, name: str) -> tuple[str, ...]:
    """Funzioni dello stesso file che chiamano il simbolo."""
    return tuple(
        sorted(
            other
            for other, node in _top_functions(source).items()
            if other != name and name in _called(node)
        )
    )
