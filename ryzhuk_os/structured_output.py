"""Schema-first validation for internal AI actions.

Validation is deterministic and happens before an action is authorized. The
validator treats model output as untrusted data, never as policy.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any
import json
from jsonschema import Draft202012Validator, SchemaError

@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    value: Any
    errors: tuple[str, ...]
    normalized: str = ""

def validate(value: Any, schema: dict[str, Any], *, max_bytes: int = 1_000_000) -> ValidationResult:
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        return ValidationResult(False, value, (f"invalid schema: {exc.message}",))
    try:
        raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        return ValidationResult(False, value, (f"not JSON-serializable: {exc}",))
    if len(raw.encode("utf-8")) > max_bytes:
        return ValidationResult(False, value, (f"output exceeds {max_bytes} bytes",))
    errors = tuple(
        f"{list(error.absolute_path)}: {error.message}"
        for error in Draft202012Validator(schema).iter_errors(value)
    )
    return ValidationResult(not errors, value, errors, raw if not errors else "")
