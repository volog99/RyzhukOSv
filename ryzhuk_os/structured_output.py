"""Bounded structured-output validation for governed agent results."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    value: Any = None
    errors: tuple[str, ...] = ()


def validate(
    value: Any, schema: dict[str, Any], *, max_bytes: int = 1_000_000
) -> ValidationResult:
    try:
        Draft202012Validator.check_schema(schema)
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    except Exception as exc:
        return ValidationResult(
            False, errors=(f"serialization/schema error: {type(exc).__name__}",)
        )
    if len(encoded) > max_bytes:
        return ValidationResult(False, errors=("output exceeds maximum size",))
    errors = tuple(e.message for e in Draft202012Validator(schema).iter_errors(value))
    return ValidationResult(not errors, value if not errors else None, errors[:20])
