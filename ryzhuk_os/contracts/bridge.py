"""Contratto comune dei ponti P: richiesta e risposta in JSON (S05).

Lo spec «Plancia della squadra» (sez. 9 e 10.1) chiama «ponte» un programma
esterno (Rust, TypeScript…) con cui Python parla in JSON via subprocess/stdio:
Weave per primo, ccusage dopo. Ogni ponte usa le stesse due forme:

- `BridgeRequest`: quale ponte, quale versione del programma, quale comando e
  con quali argomenti (un oggetto JSON);
- `BridgeResponse`: l'esito (`ok`), il risultato (un oggetto JSON) oppure un
  errore tipizzato (`BridgeError`, con un codice fra `ERROR_CODES` e un
  messaggio in italiano per chi guarda la plancia).

Non si esporta da `contracts/__init__.py`: si importa da questo modulo.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from typing import Any, ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text

# Codici d'errore: il ponte li usa per dire perche' non ha una risposta.
DENIED = "denied"  # permesso spento, negato o strumento in quarantena
NOT_INSTALLED = "not_installed"  # il programma non c'e' sul PC
VERSION_MISMATCH = "version_mismatch"  # c'e', ma non e' la versione attesa
TIMEOUT = "timeout"  # non ha risposto in tempo ed e' stato fermato
FAILED = "failed"  # e' uscito con un codice d'errore
INVALID_OUTPUT = "invalid_output"  # ha risposto, ma non con un oggetto JSON
INVALID_REQUEST = "invalid_request"  # la richiesta non e' accettata dal ponte
ERROR_CODES = (
    DENIED,
    NOT_INSTALLED,
    VERSION_MISMATCH,
    TIMEOUT,
    FAILED,
    INVALID_OUTPUT,
    INVALID_REQUEST,
)

# Un comando e' una parola sola: niente spazi e niente trattino iniziale, cosi'
# non puo' diventare un'opzione del programma.
COMMAND_PATTERN = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
BRIDGE_PATTERN = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
MAX_TIMEOUT_SECONDS = 600.0

BAD_COMMAND = "il comando del ponte e' una parola sola in minuscolo, senza spazi"
BAD_BRIDGE = "il nome del ponte e' una parola sola in minuscolo, senza spazi"
BAD_ARGUMENTS = "gli argomenti del ponte sono un oggetto JSON"
BAD_RESULT = "il risultato del ponte e' un oggetto JSON"
BAD_TIMEOUT = "il tempo massimo del ponte e' fra 0 e 600 secondi"
OK_WITH_ERROR = "una risposta riuscita non ha errore"
FAILED_WITHOUT_ERROR = "una risposta non riuscita ha bisogno dell'errore"
FAILED_WITH_RESULT = "una risposta non riuscita non ha risultato"


def _json_object(value: Any, message: str) -> dict:
    """Un oggetto JSON vero: chiavi testo e valori serializzabili."""
    if value is None:
        return {}
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ContractValidationError(message)
    try:
        # Copia profonda attraverso JSON: nessuno cambia la richiesta da fuori.
        copied = json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as error:
        raise ContractValidationError(message) from error
    return copied


@dataclass(frozen=True)
class BridgeError:
    """Perche' il ponte non ha una risposta: codice tipizzato e messaggio."""

    code: str
    message: str

    def __post_init__(self):
        if self.code not in ERROR_CODES:
            raise ContractValidationError(
                "codice d'errore del ponte sconosciuto: " + str(self.code)
            )
        require_text("message", self.message)

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message}

    @classmethod
    def from_dict(cls, data: dict) -> "BridgeError":
        return cls(code=str(data.get("code") or ""), message=str(data.get("message") or ""))


@dataclass(frozen=True)
class BridgeRequest:
    """Una richiesta a un ponte: programma, versione, comando e argomenti."""

    request_id: str
    bridge: str
    program_version: str
    command: str
    arguments: dict = field(default_factory=dict)
    timeout_seconds: float = 30.0
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "bridge-request"

    def __post_init__(self):
        require_text("request_id", self.request_id)
        require_text("program_version", self.program_version)
        if not BRIDGE_PATTERN.match(self.bridge or ""):
            raise ContractValidationError(BAD_BRIDGE)
        if not COMMAND_PATTERN.match(self.command or ""):
            raise ContractValidationError(BAD_COMMAND)
        object.__setattr__(self, "arguments", _json_object(self.arguments, BAD_ARGUMENTS))
        timeout = self.timeout_seconds
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or not 0 < timeout <= MAX_TIMEOUT_SECONDS
        ):
            raise ContractValidationError(BAD_TIMEOUT)

    def to_dict(self) -> dict:
        return {
            "kind": "request",
            "requestId": self.request_id,
            "bridge": self.bridge,
            "programVersion": self.program_version,
            "command": self.command,
            "arguments": json.loads(json.dumps(self.arguments)),
            "timeoutSeconds": self.timeout_seconds,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BridgeRequest":
        timeout = data.get("timeoutSeconds")
        return cls(
            request_id=str(data.get("requestId") or ""),
            bridge=str(data.get("bridge") or ""),
            program_version=str(data.get("programVersion") or ""),
            command=str(data.get("command") or ""),
            arguments=data.get("arguments") or {},
            timeout_seconds=30.0 if timeout is None else timeout,
            schema_version=str(data.get("schemaVersion") or "1.0"),
        )


@dataclass(frozen=True)
class BridgeResponse:
    """La risposta di un ponte: un risultato oppure un errore, mai tutti e due."""

    request_id: str
    bridge: str
    ok: bool
    result: dict = field(default_factory=dict)
    error: BridgeError | None = None
    exit_code: int | None = None
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "bridge-response"

    def __post_init__(self):
        require_text("request_id", self.request_id)
        if not BRIDGE_PATTERN.match(self.bridge or ""):
            raise ContractValidationError(BAD_BRIDGE)
        object.__setattr__(self, "result", _json_object(self.result, BAD_RESULT))
        if self.ok and self.error is not None:
            raise ContractValidationError(OK_WITH_ERROR)
        if not self.ok and self.error is None:
            raise ContractValidationError(FAILED_WITHOUT_ERROR)
        if not self.ok and self.result:
            raise ContractValidationError(FAILED_WITH_RESULT)

    @classmethod
    def failure(
        cls,
        request: BridgeRequest,
        code: str,
        message: str,
        exit_code: int | None = None,
    ) -> "BridgeResponse":
        return cls(
            request_id=request.request_id,
            bridge=request.bridge,
            ok=False,
            error=BridgeError(code, message),
            exit_code=exit_code,
        )

    def to_dict(self) -> dict:
        return {
            "kind": "response",
            "requestId": self.request_id,
            "bridge": self.bridge,
            "ok": self.ok,
            "result": json.loads(json.dumps(self.result)),
            "error": self.error.to_dict() if self.error else None,
            "exitCode": self.exit_code,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BridgeResponse":
        error = data.get("error")
        exit_code = data.get("exitCode")
        return cls(
            request_id=str(data.get("requestId") or ""),
            bridge=str(data.get("bridge") or ""),
            ok=data.get("ok") is True,
            result=data.get("result") or {},
            error=BridgeError.from_dict(error) if isinstance(error, dict) else None,
            exit_code=exit_code if isinstance(exit_code, int) else None,
            schema_version=str(data.get("schemaVersion") or "1.0"),
        )


register_contract(BridgeRequest.CONTRACT_TYPE, "1.0", BridgeRequest)
register_contract(BridgeResponse.CONTRACT_TYPE, "1.0", BridgeResponse)
