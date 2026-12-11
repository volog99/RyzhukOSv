from __future__ import annotations

from typing import Any

from .common import ContractError


class UnknownContractType(ContractError):
    pass


class UnsupportedSchemaVersion(ContractError):
    pass


_REGISTRY: dict[tuple[str, str], Any] = {}


def register_contract(contract_type: str, version: str, cls: type) -> None:
    _REGISTRY[(contract_type, version)] = cls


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
    if cls is None:
        raise UnsupportedSchemaVersion(f"{contract_type}@{version}")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ContractError("data must be an object")
    return cls.from_dict(data)
