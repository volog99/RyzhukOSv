from __future__ import annotations

from typing import Any

from .common import ContractError


class UnknownContractType(ContractError):
    pass


class UnsupportedSchemaVersion(ContractError):
    pass


_REGISTRY: dict[tuple[str, str], Any] = {}
# Tipi con versione intera che si leggono anche da un dato piu' nuovo (in sola
# lettura): tipo -> (versione registrata, classe).
_FORWARD: dict[str, tuple[int, Any]] = {}


def register_contract(contract_type: str, version: str, cls: type, avanti: bool = False) -> None:
    """Registra una classe; con `avanti` un dato di versione intera piu' nuova si legge comunque."""
    _REGISTRY[(contract_type, version)] = cls
    if avanti:
        _FORWARD[contract_type] = (int(version), cls)


def _forward_class(contract_type: str, version: str) -> Any:
    known = _FORWARD.get(contract_type)
    if known is None or not version.isdigit():
        return None
    return known[1] if int(version) > known[0] else None


def encode_contract(contract: Any) -> dict:
    # Il registro usa versioni in testo; i contratti con `schema_version` intero (motore) si allineano qui.
    version = str(getattr(contract, "schema_version", ""))
    contract_type = getattr(contract, "CONTRACT_TYPE", "")
    if not contract_type:
        contract_type = next(
            (
                name
                for (name, item_version), cls in _REGISTRY.items()
                if cls is type(contract) and item_version == version
            ),
            "",
        )
    if (contract_type, version) not in _REGISTRY:
        raise UnknownContractType(contract_type or type(contract).__name__)
    return {
        "contractType": contract_type,
        "schemaVersion": version,
        "data": contract.to_dict(),
    }


def decode_contract(payload: dict):
    contract_type = str(payload.get("contractType") or "")
    version = str(payload.get("schemaVersion") or "")
    if not any(name == contract_type for name, _ in _REGISTRY):
        raise UnknownContractType(contract_type)
    cls = _REGISTRY.get((contract_type, version))
    forward: Any = None if cls is not None else _forward_class(contract_type, version)
    if cls is None and forward is None:
        raise UnsupportedSchemaVersion(f"{contract_type}@{version}")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ContractError("data must be an object")
    if cls is None:
        # Scritto da un codice piu' nuovo: vale la versione della busta, e l'oggetto
        # resta in sola lettura (la ricodifica non trova la versione registrata).
        return forward.from_dict(dict(data, schemaVersion=int(version)))
    return cls.from_dict(data)
