"""Contratto della busta delle API locali di Weave (SPEC 003 §8, tappa S10b).

Ogni risposta di `weave_api.WeaveApi.handle` ha una di due forme:

- `{"ok": true, "data": {...}}`;
- `{"ok": false, "error": {code, message, retryable, details, correlation_id}}`.

`WeaveError` fissa l'errore stabile: un codice fra `ERROR_CODES` (i 14 di SPEC 003 §8 piu'
quattro per la facciata), un messaggio in italiano, `details` con soli valori semplici (niente
strutture annidate che potrebbero portare fuori dati interni). `WeaveResponse` e' la busta.
Schema: `schemas/contracts/weave-response.schema.json`.

Non si esporta da `contracts/__init__.py`: si importa da questo modulo.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text

SPEC_003_CODES = (
    "STALE_BASE", "CLAIM_EXPIRED", "FENCING_REJECTED", "POLICY_DENIED", "SPEC_STALE",
    "DEPENDENCY_CHANGED", "CONFLICT_UNRESOLVED", "GATE_FAILED", "RECEIPT_MISMATCH",
    "APPROVAL_REQUIRED", "HEAD_MOVED", "BUDGET_EXCEEDED", "INVALID_PATH", "UNSUPPORTED_FILE_TYPE",
)  # fmt: skip
# Codici della facciata, oltre lo spec: richiesta malformata, risorsa assente, contenuto perso
# dal disco, guasto interno (che esce senza i suoi dettagli).
API_CODES = ("INVALID_REQUEST", "NOT_FOUND", "BLOB_MISSING", "INTERNAL")
ERROR_CODES = frozenset(SPEC_003_CODES + API_CODES)

BAD_CODE = "codice d'errore di Weave sconosciuto: "
BAD_RETRYABLE = "«retryable» e' vero o falso"
BAD_DETAILS = "i dettagli dell'errore sono un oggetto con chiavi testo e valori semplici"
BAD_DATA = "i dati della risposta sono un oggetto JSON"
OK_WITH_ERROR = "una risposta riuscita non ha errore"
FAILED_WITHOUT_ERROR = "una risposta non riuscita ha bisogno dell'errore"
FAILED_WITH_DATA = "una risposta non riuscita non ha dati"
_SCALARS = (str, int, float, bool, type(None))


def _details(value: Any) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ContractValidationError(BAD_DETAILS)
    for key, item in value.items():
        if not isinstance(key, str) or not isinstance(item, _SCALARS):
            raise ContractValidationError(BAD_DETAILS)
    return dict(value)


def _data(value: Any) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ContractValidationError(BAD_DATA)
    try:  # copia attraverso JSON: nessuno cambia la risposta da fuori
        return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as error:
        raise ContractValidationError(BAD_DATA) from error


@dataclass(frozen=True)
class WeaveError:
    """Errore stabile di Weave: codice chiuso, messaggio, riprovabile, dettagli, correlazione."""

    code: str
    message: str
    correlation_id: str
    retryable: bool = False
    details: dict = field(default_factory=dict)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "weave-error"

    def __post_init__(self):
        if self.code not in ERROR_CODES:
            raise ContractValidationError(BAD_CODE + str(self.code))
        require_text("message", self.message)
        require_text("correlation_id", self.correlation_id)
        if not isinstance(self.retryable, bool):
            raise ContractValidationError(BAD_RETRYABLE)
        object.__setattr__(self, "details", _details(self.details))

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
            "details": dict(self.details),
            "correlation_id": self.correlation_id,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "WeaveError":
        return cls(
            code=str(data.get("code") or ""),
            message=str(data.get("message") or ""),
            correlation_id=str(data.get("correlation_id") or ""),
            retryable=data.get("retryable", False),
            details=data.get("details") or {},
        )


@dataclass(frozen=True)
class WeaveResponse:
    """La busta di ogni risposta: dati oppure errore, mai tutti e due."""

    ok: bool
    data: dict | None = None
    error: WeaveError | None = None
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "weave-response"

    def __post_init__(self):
        if not isinstance(self.ok, bool):
            raise ContractValidationError("«ok» e' vero o falso")
        if self.ok:
            if self.error is not None:
                raise ContractValidationError(OK_WITH_ERROR)
            object.__setattr__(self, "data", _data(self.data))
            return
        if not isinstance(self.error, WeaveError):
            raise ContractValidationError(FAILED_WITHOUT_ERROR)
        if self.data is not None:
            raise ContractValidationError(FAILED_WITH_DATA)

    def to_dict(self) -> dict:
        if self.ok or self.error is None:  # senza errore la busta e' riuscita (__post_init__)
            return {"ok": True, "data": json.loads(json.dumps(self.data or {}))}
        return {"ok": False, "error": self.error.to_dict()}

    @classmethod
    def from_dict(cls, data: dict) -> "WeaveResponse":
        ok = data.get("ok")
        if not isinstance(ok, bool):
            raise ContractValidationError("«ok» e' vero o falso")
        if ok:
            return cls(ok=True, data=data.get("data"))
        error = data.get("error")
        return cls(ok=False, error=WeaveError.from_dict(error) if isinstance(error, dict) else None)


register_contract(WeaveError.CONTRACT_TYPE, "1.0", WeaveError)
register_contract(WeaveResponse.CONTRACT_TYPE, "1.0", WeaveResponse)
