"""Verifica di completezza di `.cline/memory/contract-registry.md` (incarico T-004).

Il registro deve elencare tutte le rotte montate da `ryzhuk_os/server.py` e tutti i
tipi registrati con `register_contract` in `ryzhuk_os/contracts/`. Questo script
ricostruisce entrambe le liste dal codice ed esce con codice 1 se il registro omette
una rotta, inventa una riga, usa ID fuori formato o ripete un ID.

Uso: `python -m scripts.verify_contract_registry`
"""

from __future__ import annotations

import importlib
import pathlib
import re
import sys

REGISTRY_DOC = pathlib.Path(".cline/memory/contract-registry.md")
SERVER = pathlib.Path("ryzhuk_os/server.py")
CONTRACT_MODULES = (
    "agent_session",
    "artifacts",
    "behavior",
    "bridge",
    "channel",
    "cognitive",
    "code_memory",
    "compute",
    "connection_map",
    "costs",
    "desktop_actions",
    "division_bundle",
    "dogfood",
    "environment",
    "event_envelope",
    "events",
    "external_agent",
    "failure_memory",
    "github_action",
    "graph",
    "handoff",
    "improvement",
    "localization",
    "manager_decision",
    "model_management",
    "models",
    "motore",
    "observation",
    "project",
    "project_card",
    "project_rules",
    "research",
    "routing",
    "schedule",
    "security",
    "squad",
    "tools",
    "weave",
    "work_order",
    "workflow",
)
# La tabella rende l'alternazione senza pipe (che spezzerebbero le celle
# Markdown).
_PATH_ALIASES = {"{approve,deny,postpone}": "(approve|deny|postpone)"}


def _registry_contract_types() -> set[str]:
    from ryzhuk_os.contracts import codec

    for name in CONTRACT_MODULES:
        importlib.import_module("ryzhuk_os.contracts." + name)
    return {contract_type for (contract_type, _version) in codec._REGISTRY}


def _server_paths() -> set[str]:
    source = SERVER.read_text(encoding="utf-8")
    return set(re.findall(r'@route\("[A-Z]+",\s*"(/api/[^"]*)"', source))


def _documented(doc: str) -> tuple[set[str], set[str], list[str], list[str]]:
    """Restituisce (contratti, path, ID contratto, ID API) documentati."""
    data_rows = re.findall(
        r"^\| (rz\.[a-z]+\.[a-z0-9_]+) \| ([a-z][a-z0-9_.-]*) \| (\w+) \| ([\w/.]+) \| ([\d.]+) "
        r"\| (implemented) \|",
        doc,
        re.MULTILINE,
    )
    api_rows = re.findall(
        r"^\| (rz\.api\.[a-z0-9_]+) \| [A-Z, ]+ \| (/api/[^ |]+) \| "
        r"[A-Za-z/+(). -]+ \| implemented \|",
        doc,
        re.MULTILINE,
    )
    contract_types = {row[1] for row in data_rows}
    contract_ids = [row[0] for row in data_rows]
    paths = {_normalise(row[1]) for row in api_rows}
    api_ids = [row[0] for row in api_rows]
    return contract_types, paths, contract_ids, api_ids


def _normalise(path: str) -> str:
    for rendered, real in _PATH_ALIASES.items():
        path = path.replace(rendered, real)
    return path


def main() -> int:
    if not REGISTRY_DOC.exists():
        print(f"registro mancante: {REGISTRY_DOC}")
        return 1

    doc = REGISTRY_DOC.read_text(encoding="utf-8")
    contract_types, paths, contract_ids, api_ids = _documented(doc)
    runtime_types = _registry_contract_types()
    server_paths = _server_paths()

    problems: list[str] = []
    expected_contracts = len(runtime_types)
    if contract_types != runtime_types:
        missing = sorted(runtime_types - contract_types)
        extra = sorted(contract_types - runtime_types)
        # I nomi degli ID contengono underscore, i CONTRACT_TYPE i trattini.
        problems.append(f"contratti mancanti: {missing}")
        problems.append(f"contratti inventati: {extra}")
    if paths != server_paths:
        problems.append(f"rotte senza riga: {sorted(server_paths - paths)}")
        problems.append(f"righe per rotte inesistenti: {sorted(paths - server_paths)}")
    for contract_id in contract_ids:
        if not re.fullmatch(r"rz\.(data|event)\.[a-z0-9_]+", contract_id):
            problems.append(f"ID contratto fuori formato: {contract_id}")
    duplicates = sorted({i for i in api_ids if api_ids.count(i) > 1})
    if duplicates:
        problems.append(f"ID API ripetuti: {duplicates}")

    print(
        "contratti: "
        f"{len(contract_types)}/{expected_contracts} (registro/runtime) — "
        f"rotte: {len(paths)}/{len(server_paths)} (registro/server)"
    )
    if problems:
        for problem in problems:
            print("  KO  " + problem)
        return 1
    print("registro contratti completo e coerente")
    return 0


if __name__ == "__main__":
    sys.exit(main())
