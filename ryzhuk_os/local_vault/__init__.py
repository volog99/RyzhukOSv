"""Vault locale secretless: nessuna API restituisce valori in chiaro."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse

from ryzhuk_os.agency_contracts import TaintedValue
from ryzhuk_os.contracts.common import ContractValidationError, require_text


@dataclass(frozen=True)
class CredentialUseIntent:
    credential_id: str
    origin: str
    field_purpose: str
    action: str


class LocalAccessVault:
    def __init__(self) -> None:
        self._entries: dict[str, tuple[str, str]] = {}

    def put(self, credential_id: str, origin: str, secret: str) -> None:
        require_text("credential id", credential_id)
        self._validate_origin(origin)
        require_text("secret", secret)
        self._entries[credential_id] = (origin, secret)

    def use(
        self,
        intent: CredentialUseIntent,
        *,
        redirect_origin: str = "",
        frame_origin: str = "",
    ) -> dict:
        entry = self._entries.get(intent.credential_id)
        if entry is None:
            raise ContractValidationError("unknown local credential")
        origin, _secret = entry
        if (
            intent.origin != origin
            or redirect_origin not in {"", origin}
            or frame_origin not in {"", origin}
        ):
            raise ContractValidationError("credential origin binding denied")
        self._validate_origin(intent.origin)
        return {
            "credentialId": intent.credential_id,
            "applied": True,
            "result": "redacted",
        }

    @staticmethod
    def _validate_origin(origin: str) -> None:
        parsed = urlparse(origin)
        if (
            parsed.scheme != "https"
            or not parsed.netloc
            or parsed.hostname is None
            or not parsed.hostname.isascii()
        ):
            raise ContractValidationError(
                "credential requires an exact HTTPS ASCII origin"
            )


def api_egress(value: TaintedValue) -> str:
    if not value.api_safe():
        raise ContractValidationError(
            "local-only or credential data cannot cross API egress"
        )
    return value.value
