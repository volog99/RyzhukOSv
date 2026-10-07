"""Il contratto della decisione di routing (RFC-007, T-012, requisito 7).

Una riga per ogni decisione del router nel percorso reale: candidati offerti,
modello scelto, motivo, modalita' costi, avviso VRAM (se il candidato locale
non ci stava tutto) ed etichetta per la plancia («locale · gratis» o il costo).
Non calcola nulla: incapsula solo cio' che `router.py` ha gia' deciso.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now


@dataclass(frozen=True)
class RoutingDecisionRecord:
    chosen: str
    reason: str
    candidates: tuple[str, ...] = ()
    cost_mode: str = "budget_protetto"
    warning: str = ""
    label: str = ""
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "routing-decision"

    def __post_init__(self) -> None:
        require_text("chosen", self.chosen)
        require_text("reason", self.reason)
        if self.cost_mode not in ("zero_budget", "budget_protetto", "premium"):
            raise ContractValidationError(
                "modalita' costi sconosciuta: " + self.cost_mode
            )

    def to_dict(self) -> dict:
        return {
            "chosen": self.chosen,
            "reason": self.reason,
            "candidates": list(self.candidates),
            "costMode": self.cost_mode,
            "warning": self.warning,
            "label": self.label,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RoutingDecisionRecord":
        return cls(
            chosen=str(data.get("chosen", "")),
            reason=str(data.get("reason", "")),
            candidates=tuple(data.get("candidates") or ()),
            cost_mode=str(data.get("costMode", "budget_protetto")),
            warning=str(data.get("warning", "")),
            label=str(data.get("label", "")),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(RoutingDecisionRecord.CONTRACT_TYPE, "1.0", RoutingDecisionRecord)
