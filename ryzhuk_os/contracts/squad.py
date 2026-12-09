"""Squadra = stanza esistente, con un capo-squadra e membri con ruolo e modello (S03).

Lo spec «Plancia della squadra» (sez. 3 e 9) sostituisce gli Uffici con le
squadre: l'id della squadra e' l'id della stanza (`rooms`), il capo-squadra e'
quello di `organization.py` (`ROOM_LEAD_PREFIX`) e deve essere un membro. Non
si esporta da `contracts/__init__.py`: si importa da questo modulo.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text

NO_LEAD = "una squadra ha bisogno di un capo-squadra"


def _catalog() -> dict:
    # Importazione tardiva: `providers` tira dentro httpx e il listino, e un
    # contratto non deve pesare su chi lo importa soltanto.
    from ryzhuk_os.providers import CATALOG

    return CATALOG


@dataclass(frozen=True)
class SquadMember:
    """Un agente della squadra, con il suo ruolo e il modello che usa."""

    agent_id: str
    role: str
    provider: str
    model: str

    def __post_init__(self):
        require_text("agent_id", self.agent_id)
        require_text("role", self.role)
        require_text("provider", self.provider)
        require_text("model", self.model)
        catalog = _catalog()
        if self.provider not in catalog:
            raise ContractValidationError("servizio fuori catalogo: " + self.provider)
        offered = catalog[self.provider]
        # Un catalogo vuoto (ollama, custom) vuol dire «i modelli sulla macchina».
        if offered and self.model not in offered:
            raise ContractValidationError(
                "modello fuori catalogo per " + self.provider + ": " + self.model
            )

    def to_dict(self) -> dict:
        return {
            "agentId": self.agent_id,
            "role": self.role,
            "provider": self.provider,
            "model": self.model,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SquadMember":
        return cls(
            agent_id=str(data.get("agentId") or ""),
            role=str(data.get("role") or ""),
            provider=str(data.get("provider") or ""),
            model=str(data.get("model") or ""),
        )


@dataclass(frozen=True)
class Squad:
    """La squadra: id della stanza, capo-squadra obbligatorio e membri unici."""

    id: str
    lead_agent_id: str
    members: tuple[SquadMember, ...]
    name: str = ""
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "squad"

    def __post_init__(self):
        require_text("id", self.id)
        if not (self.lead_agent_id or "").strip():
            raise ContractValidationError(NO_LEAD)
        if not self.members:
            raise ContractValidationError("una squadra ha almeno il capo-squadra come membro")
        seen: set[str] = set()
        for member in self.members:
            if member.agent_id in seen:
                raise ContractValidationError(
                    "un agente compare due volte nella squadra: " + member.agent_id
                )
            seen.add(member.agent_id)
        if self.lead_agent_id not in seen:
            raise ContractValidationError("il capo-squadra deve essere un membro della squadra")

    @property
    def lead(self) -> SquadMember:
        return next(item for item in self.members if item.agent_id == self.lead_agent_id)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "leadAgentId": self.lead_agent_id,
            "members": [item.to_dict() for item in self.members],
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Squad":
        return cls(
            id=str(data.get("id") or ""),
            name=str(data.get("name") or ""),
            lead_agent_id=str(data.get("leadAgentId") or ""),
            members=tuple(SquadMember.from_dict(item) for item in data.get("members") or ()),
            schema_version=str(data.get("schemaVersion") or "1.0"),
        )


register_contract(Squad.CONTRACT_TYPE, "1.0", Squad)
