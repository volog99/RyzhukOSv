"""Registrazione del bundle di divisione firmato nel contract_store (RFC-010 SS4.1, T-030).

Il payload e' il bundle `rz.integration.division_bundle` 1.0 cosi' come lasciato
dal Gate (schema, firma e approvazione gia' verificati da `ryzhuk_os.division_bundle`
prima del salvataggio): questo contratto lo conserva com'e', senza reinterpretarlo.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text

STATUSES = ("issued", "superseded")


@dataclass(frozen=True)
class DivisionBundleRecord:
    id: str  # bundle_id, "<slug>@<semver>"
    division: str
    version: str
    payload: dict
    status: str = "issued"
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "division-bundle"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("division", self.division)
        require_text("version", self.version)
        if self.status not in STATUSES:
            raise ContractValidationError("stato bundle sconosciuto: " + self.status)
        if not isinstance(self.payload, dict) or not self.payload:
            raise ContractValidationError("il payload del bundle non puo' essere vuoto")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "division": self.division,
            "version": self.version,
            "payload": self.payload,
            "status": self.status,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DivisionBundleRecord":
        return cls(
            id=str(data.get("id", "")),
            division=str(data.get("division", "")),
            version=str(data.get("version", "")),
            payload=dict(data.get("payload") or {}),
            status=str(data.get("status", "issued")),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(DivisionBundleRecord.CONTRACT_TYPE, "1.0", DivisionBundleRecord)
