from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any


class ContractError(ValueError):
    pass


class ContractValidationError(ContractError):
    pass


class ContractConflict(ContractError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def require_text(name: str, value: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise ContractValidationError(f"{name} must not be empty")
    return cleaned


def json_value(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (tuple, list)):
        return [json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): json_value(item) for key, item in value.items()}
    return value


def canonical_json(value: Any) -> str:
    return json.dumps(
        json_value(value), ensure_ascii=False, separators=(",", ":"), sort_keys=True
    )
