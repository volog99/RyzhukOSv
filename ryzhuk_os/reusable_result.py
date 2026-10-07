"""Reusable partial-result ledger for governed agent work.

A result can be insufficient for acceptance yet still contain verified, reusable
evidence. This module classifies that evidence so retries can continue from it
instead of paying to regenerate the same useful work.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum
from typing import Any


class ResultDisposition(str, Enum):
    ACCEPT = "accept"
    REUSE = "reuse"
    REGENERATE = "regenerate"
    REJECT = "reject"


@dataclass(frozen=True)
class ReusableResult:
    result_id: str
    work_order_id: str
    content: Any
    usable_fraction: float
    verified_fraction: float
    missing: tuple[str, ...] = ()
    contradictions: tuple[str, ...] = ()
    source_refs: tuple[str, ...] = ()
    expires_at: float | None = None

    def __post_init__(self) -> None:
        if not self.result_id.strip() or not self.work_order_id.strip():
            raise ValueError("result_id and work_order_id are required")
        if not 0.0 <= self.usable_fraction <= 1.0:
            raise ValueError("usable_fraction must be between 0 and 1")
        if not 0.0 <= self.verified_fraction <= 1.0:
            raise ValueError("verified_fraction must be between 0 and 1")

    @property
    def reusable(self) -> bool:
        return self.usable_fraction > 0.0 and not self.contradictions


@dataclass(frozen=True)
class ReuseDecision:
    disposition: ResultDisposition
    reason: str
    reusable_fraction: float = 0.0
    remaining_work: tuple[str, ...] = ()


def canonical_digest(value: Any) -> str:
    """Stable content identity for deduplication and no-repeat decisions."""
    try:
        encoded = json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
    except (TypeError, ValueError):
        encoded = repr(value)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def assess_reuse(
    result: ReusableResult | None,
    *,
    required_parts: tuple[str, ...] = (),
    quality_threshold: float = 0.80,
    now: float | None = None,
) -> ReuseDecision:
    """Decide whether an unsuccessful result should seed the next attempt.

    Verification is deliberately separate from usefulness: unverified content
    may be reused as context/evidence, but never silently promoted to accepted
    output. Contradictory or expired results are discarded.
    """
    if result is None:
        return ReuseDecision(ResultDisposition.REGENERATE, "no prior result")

    if result.expires_at is not None and now is not None and result.expires_at <= now:
        return ReuseDecision(ResultDisposition.REJECT, "result expired")

    if result.contradictions:
        return ReuseDecision(ResultDisposition.REJECT, "result contains contradictions")

    missing = tuple(dict.fromkeys(required_parts or result.missing))
    usable = result.usable_fraction
    verified = result.verified_fraction

    if usable >= quality_threshold and not missing and verified >= quality_threshold:
        return ReuseDecision(
            ResultDisposition.ACCEPT,
            "result satisfies reuse threshold and verification target",
            usable,
        )

    if usable > 0.0:
        return ReuseDecision(
            ResultDisposition.REUSE,
            "retain usable evidence and continue only missing work",
            usable,
            missing,
        )

    return ReuseDecision(
        ResultDisposition.REGENERATE, "no usable evidence remains", 0.0, missing
    )
