"""Bridge partial-result reuse with existing durable checkpoints.

No new persistence is introduced: checkpoint payloads remain authoritative in
WorkflowStore. This adapter only interprets a checkpoint through the reusable
result policy before another AI attempt is started.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .reusable_result import (
    ResultDisposition,
    ReusableResult,
    ReuseDecision,
    assess_reuse,
)


@dataclass(frozen=True)
class RecoverySeed:
    work_order_id: str
    checkpoint_position: int
    content: Any
    decision: ReuseDecision


def checkpoint_to_result(
    *,
    work_order_id: str,
    checkpoint_position: int,
    payload: dict[str, Any],
) -> ReusableResult | None:
    """Extract a reusable result only when the checkpoint explicitly carries one.

    The adapter never guesses that arbitrary checkpoint data is an accepted
    result. Producers must provide usableFraction/verifiedFraction and may
    provide missing/sourceRefs/contradictions/expiry.
    """
    raw = payload.get("reusableResult")
    if not isinstance(raw, dict):
        return None

    try:
        return ReusableResult(
            result_id=str(raw["resultId"]),
            work_order_id=work_order_id,
            content=raw.get("content"),
            usable_fraction=float(raw.get("usableFraction", 0.0)),
            verified_fraction=float(raw.get("verifiedFraction", 0.0)),
            missing=tuple(str(x) for x in raw.get("missing", ())),
            contradictions=tuple(str(x) for x in raw.get("contradictions", ())),
            source_refs=tuple(str(x) for x in raw.get("sourceRefs", ())),
            expires_at=(
                float(raw["expiresAt"]) if raw.get("expiresAt") is not None else None
            ),
        )
    except (KeyError, TypeError, ValueError):
        return None


def seed_from_checkpoint(
    *,
    work_order_id: str,
    checkpoint_position: int,
    payload: dict[str, Any],
    required_parts: tuple[str, ...] = (),
    quality_threshold: float = 0.80,
    now: float | None = None,
) -> RecoverySeed | None:
    result = checkpoint_to_result(
        work_order_id=work_order_id,
        checkpoint_position=checkpoint_position,
        payload=payload,
    )
    if result is None:
        return None

    decision = assess_reuse(
        result,
        required_parts=required_parts,
        quality_threshold=quality_threshold,
        now=now,
    )
    if decision.disposition in {ResultDisposition.ACCEPT, ResultDisposition.REUSE}:
        return RecoverySeed(
            work_order_id=work_order_id,
            checkpoint_position=checkpoint_position,
            content=result.content,
            decision=decision,
        )
    return None
