"""Regole pure del Live Workspace: manifesto, revisione, file seriali, simboli, preflight di scrittura.

SPEC Weave 003 §1 (revisione = hash del manifesto), §5 (politiche per tipo di file) e
§4.5 (preflight). Nessun accesso a disco o database: si testa da solo.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from typing import Mapping

from .weave_live_fs import MAX_FILE_BYTES, sha256_hex
from .weave_rules import (
    REGIME_SYMBOLS,
    _top_functions,
    file_regime,
    protected_reason,
    symbol_hash,
)

_SERIAL_NAMES = (
    "package-lock.json",
    "yarn.lock",
    "poetry.lock",
    "pipfile.lock",
    "cargo.lock",
    "go.sum",
)
_SERIAL_PARTS = ("migrations", "migration", "infra", "terraform", ".github")
_SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bsk-[A-Za-z0-9_-]{20,}|\bghp_[A-Za-z0-9]{30,}|\bAKIA[0-9A-Z]{16}\b"
)

# Stati di una proposta: accettata (APPROVED) non e' promossa (PROMOTED), §3.
PROPOSED, RECONCILED, VERIFIED, APPROVED, PROMOTED = (
    "PROPOSED", "RECONCILED", "VERIFIED", "APPROVED", "PROMOTED",
)  # fmt: skip
CONFLICT, STALE, REJECTED, CANCELLED = "CONFLICT", "STALE", "REJECTED", "CANCELLED"
DROPPED = (REJECTED, CANCELLED)


def manifest_json(manifest: Mapping[str, Mapping]) -> str:
    rows = [[p, e["sha256"], int(e["size"]), bool(e["exec"])] for p, e in sorted(manifest.items())]
    return json.dumps({"files": rows}, separators=(",", ":"), ensure_ascii=False)


def revision_id(manifest: Mapping[str, Mapping]) -> str:
    """Identita' di uno snapshot: hash del manifesto canonico (§1)."""
    return "sha256:" + hashlib.sha256(manifest_json(manifest).encode("utf-8")).hexdigest()


def _manifest_from(text: str) -> dict[str, dict]:
    return {p: {"sha256": s, "size": n, "exec": x} for p, s, n, x in json.loads(text)["files"]}


def _entry(data: bytes, executable: bool = False) -> dict:
    return {"sha256": sha256_hex(data), "size": len(data), "exec": executable}


def _serial(path: str) -> bool:
    low = path.lower()
    parts = low.split("/")
    return (
        parts[-1] in _SERIAL_NAMES or any(p in _SERIAL_PARTS for p in parts[:-1]) or "migrat" in low
    )


def _functions(source: str) -> dict[str, str] | None:
    try:
        return {name: symbol_hash(source, name) for name in _top_functions(source)}
    except Exception:  # noqa: BLE001 - un file non analizzabile si tratta come conflitto prudente
        return None


def _changed_functions(before: str, after: str) -> set[str] | None:
    old, new = _functions(before), _functions(after)
    if old is None or new is None:
        return None
    return {n for n in old.keys() | new.keys() if old.get(n) != new.get(n)}


def _hidden(path: str) -> bool:
    parts = path.lower().split("/")
    return parts[0] in ("data", "vault") or parts[-1].startswith(".env")


def _apply(candidate: dict, path: str, entry: dict | None) -> None:
    if entry is None:
        candidate.pop(path, None)
    else:
        candidate[path] = dict(entry)


def _write_problem(path: str, data: bytes | None) -> str:
    """Perche' una scrittura non si accetta (preflight §4.5): protetti, troppo grandi, con segreti."""
    reason = protected_reason(path)
    if reason or path.split("/")[-1].lower().startswith(".env"):
        return reason or "file di segreti"
    if data is None:
        return ""
    if not isinstance(data, (bytes, bytearray)):
        return "il contenuto deve essere in byte"
    if len(data) > MAX_FILE_BYTES:
        return "file troppo grande"
    if _SECRET.search(bytes(data).decode("utf-8", "ignore")):
        return "sembra contenere un segreto o una chiave"
    return ""


def _parts(source: bytes) -> tuple[dict[str, str], list[str]]:
    """Funzioni top-level (nome -> forma) e il resto del modulo, senza numeri di riga.

    Due funzioni con lo stesso nome: `ValueError` (chi chiama considera tutto il file).
    """
    tree = ast.parse(source.decode("utf-8"))
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    defined = [n for n in tree.body if isinstance(n, functions)]
    named = {n.name: ast.dump(n) for n in defined}
    if len(named) != len(defined):
        raise ValueError("nome di funzione ripetuto")
    return named, [ast.dump(n) for n in tree.body if not isinstance(n, functions)]


def touched_symbols(path: str, before: bytes | None, after: bytes | None) -> set[str] | None:
    """Le funzioni che una modifica tocca; `None` vuol dire tutto il file.

    Tutto il file quando e' creato o cancellato, quando non e' codice Python leggibile e
    quando cambia qualcosa fuori dalle funzioni (import, costanti): scelta prudente.
    """
    if before is None or after is None or file_regime(path) != REGIME_SYMBOLS:
        return None
    try:
        (old, old_rest), (new, new_rest) = _parts(before), _parts(after)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None  # UnicodeDecodeError e' un ValueError
    if old_rest != new_rest:
        return None
    return {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}
