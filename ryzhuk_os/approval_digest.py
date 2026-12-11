# Adattato da agent-governance-toolkit/agent-governance-python/agent-mesh/src/agentmesh/governance/approval_protocol/digest.py e binding.py
# Copyright (c) Microsoft Corporation. Licenza MIT (commit 2a3d252).
"""Impronta di un ok del capo: JSON canonico (RFC 8785, JCS) e SHA-256 (tappa S19).

Un ok vale solo per quel documento di quel progetto e di quella porta (idea, spec, prodotto):
cambia il testo, il progetto o la porta e cambia l'impronta, quindi l'ok non vale piu'.
Da `digest.py` resta il sottoinsieme di RFC 8785 senza dipendenze (chiavi in ordine UTF-16,
nessuno spazio, numeri come `Number::toString` di ECMAScript, niente NaN/Infinity); da
`binding.py` l'idea di legare l'impronta all'azione esatta, ridotta a progetto, porta e testo.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

__all__ = ["DIGEST_PREFIX", "ApprovalBinding", "canonicalize", "sha256_jcs"]

#: Prefisso di ogni impronta, per esempio ``"sha256:9f86d0..."``.
DIGEST_PREFIX = "sha256:"

# Versione della forma legata; cambia solo con una migrazione delle impronte salvate.
BINDING_VERSION = "1.0"


def _format_number(value: int | float) -> str:
    if isinstance(value, int):
        return str(value)
    if not math.isfinite(value):
        raise ValueError("JCS non serializza NaN o Infinity")
    return _format_double(value)


def _format_double(value: float) -> str:
    """Un double finito come lo scrive `Number::toString` di ECMAScript."""
    if value == 0:
        return "0"
    if value < 0:
        return "-" + _format_double(-value)
    _sign, digit_tuple, exponent = Decimal(repr(value)).as_tuple()
    digits = "".join(map(str, digit_tuple)).rstrip("0")
    exponent = int(exponent) + len(digit_tuple) - len(digits)
    k = len(digits)
    n = exponent + k  # value == 0.<digits> * 10**n
    if k <= n <= 21:
        return digits + "0" * (n - k)
    if 0 < n <= 21:
        return digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return "0." + "0" * (-n) + digits
    e = n - 1
    mantissa = digits if k == 1 else digits[0] + "." + digits[1:]
    return f"{mantissa}e{'+' if e >= 0 else '-'}{abs(e)}"


def _utf16_units(key: str) -> bytes:
    return key.encode("utf-16-be")


def _emit(value: Any, out: list[str]) -> None:
    if value is None:
        out.append("null")
    elif isinstance(value, bool):
        out.append("true" if value else "false")
    elif isinstance(value, (int, float)):
        out.append(_format_number(value))
    elif isinstance(value, str):
        out.append(json.dumps(value, ensure_ascii=False))
    elif isinstance(value, (list, tuple)):
        out.append("[")
        for index, item in enumerate(value):
            if index:
                out.append(",")
            _emit(item, out)
        out.append("]")
    elif isinstance(value, dict):
        for key in value:
            if not isinstance(key, str):
                raise TypeError("JCS: le chiavi di un oggetto devono essere testi")
        out.append("{")
        for index, key in enumerate(sorted(value, key=_utf16_units)):
            if index:
                out.append(",")
            out.append(json.dumps(key, ensure_ascii=False))
            out.append(":")
            _emit(value[key], out)
        out.append("}")
    else:
        raise TypeError("JCS: valore non serializzabile di tipo " + type(value).__name__)


def canonicalize(value: Any) -> bytes:
    """La codifica canonica UTF-8 (RFC 8785) di `value`."""
    parts: list[str] = []
    _emit(value, parts)
    return "".join(parts).encode("utf-8")


def sha256_jcs(value: Any) -> str:
    """``"sha256:<esadecimale minuscolo>"`` sulla codifica JCS di `value`."""
    return DIGEST_PREFIX + hashlib.sha256(canonicalize(value)).hexdigest()


@dataclass(frozen=True)
class ApprovalBinding:
    """Cio' che un ok del capo autorizza: il documento esatto di una porta di un progetto."""

    project_id: str
    gate: str
    document: str
    schema_version: str = BINDING_VERSION

    def to_canonical(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "project_id": self.project_id,
            "gate": self.gate,
            "document": self.document,
        }

    def digest(self) -> str:
        return sha256_jcs(self.to_canonical())
