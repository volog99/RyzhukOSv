"""Tests for reusable partial-result handling."""

from ryzhuk_os.reusable_result import (
    ResultDisposition,
    ReusableResult,
    assess_reuse,
    canonical_digest,
)


def test_partial_result_is_reused_instead_of_regenerated():
    result = ReusableResult(
        result_id="r1",
        work_order_id="wo1",
        content={"verified": ["a"], "draft": ["b"]},
        usable_fraction=0.60,
        verified_fraction=0.90,
        missing=("b",),
    )

    decision = assess_reuse(result, required_parts=("b",))

    assert decision.disposition is ResultDisposition.REUSE
    assert decision.reusable_fraction == 0.60
    assert decision.remaining_work == ("b",)


def test_fully_verified_result_can_be_accepted():
    result = ReusableResult(
        result_id="r2",
        work_order_id="wo1",
        content={"answer": 42},
        usable_fraction=1.0,
        verified_fraction=1.0,
    )

    decision = assess_reuse(result)

    assert decision.disposition is ResultDisposition.ACCEPT


def test_contradictory_result_is_rejected():
    result = ReusableResult(
        result_id="r3",
        work_order_id="wo1",
        content={},
        usable_fraction=0.8,
        verified_fraction=0.8,
        contradictions=("source mismatch",),
    )

    decision = assess_reuse(result)

    assert decision.disposition is ResultDisposition.REJECT


def test_expired_result_is_not_reused():
    result = ReusableResult(
        result_id="r4",
        work_order_id="wo1",
        content={},
        usable_fraction=0.8,
        verified_fraction=0.8,
        expires_at=10.0,
    )

    decision = assess_reuse(result, now=10.0)

    assert decision.disposition is ResultDisposition.REJECT


def test_digest_is_deterministic_for_mapping_order():
    assert canonical_digest({"b": 2, "a": 1}) == canonical_digest({"a": 1, "b": 2})
