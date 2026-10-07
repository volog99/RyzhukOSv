"""Tests for checkpoint-based partial-result recovery."""

from ryzhuk_os.recovery_reuse import checkpoint_to_result, seed_from_checkpoint
from ryzhuk_os.reusable_result import ResultDisposition


def payload(**overrides):
    value = {
        "resultId": "r1",
        "content": {"verified": ["a"]},
        "usableFraction": 0.65,
        "verifiedFraction": 0.90,
        "missing": ["b"],
        "sourceRefs": ["source-1"],
    }
    value.update(overrides)
    return {"reusableResult": value}


def test_checkpoint_can_seed_next_attempt_with_usable_work():
    seed = seed_from_checkpoint(
        work_order_id="wo1",
        checkpoint_position=7,
        payload=payload(),
        required_parts=("b",),
    )

    assert seed is not None
    assert seed.checkpoint_position == 7
    assert seed.content == {"verified": ["a"]}
    assert seed.decision.disposition is ResultDisposition.REUSE
    assert seed.decision.remaining_work == ("b",)


def test_checkpoint_result_is_not_implicitly_accepted():
    result = checkpoint_to_result(
        work_order_id="wo1",
        checkpoint_position=1,
        payload={"reusableResult": {"resultId": "r1", "content": {}}},
    )

    assert result is not None
    assert result.usable_fraction == 0.0


def test_invalid_checkpoint_payload_is_ignored():
    assert (
        checkpoint_to_result(
            work_order_id="wo1",
            checkpoint_position=1,
            payload={"reusableResult": {"content": {}}},
        )
        is None
    )


def test_contradictory_checkpoint_does_not_seed_recovery():
    assert (
        seed_from_checkpoint(
            work_order_id="wo1",
            checkpoint_position=2,
            payload=payload(contradictions=["conflict"]),
        )
        is None
    )
