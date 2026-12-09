"""Regole pure del Live Workspace: manifesto, revisione, file seriali, simboli, preflight di scrittura.

SPEC Weave 003 §1 (revisione = hash del manifesto), §5 (politiche per tipo di file) e
§4.5 (preflight). Nessun accesso a disco o database: si testa da solo.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Mapping

from .weave_live_fs import MAX_FILE_BYTES, sha256_hex
from .weave_rules import _top_functions, protected_reason, symbol_hash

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
