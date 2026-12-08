from ryzhuk_os.evaluation_score import ScoreWeights, calculate


def test_score_rewards_quality_and_reliability():
    result = calculate(
        [
            {"answered": True, "score": 9, "ms": 1000, "costUsd": 0.01},
            {"answered": True, "score": 8, "ms": 2000, "costUsd": 0.01},
            {"answered": False, "ms": 0, "costUsd": 0},
        ]
    )
    assert result.quality == 0.85
    assert result.reliability == round(2 / 3, 4)  # il punteggio arrotonda a 4 decimali
    assert 0 < result.composite < 1


def test_ungraded_runs_do_not_turn_missing_quality_into_zero():
    result = calculate(
        [
            {"answered": True, "ms": 1000, "costUsd": 0.0},
        ]
    )
    assert result.quality is None
    assert result.composite > 0


def test_weights_must_be_valid():
    try:
        ScoreWeights(quality=-1)
    except ValueError:
        pass
    else:
        raise AssertionError("negative weights must be rejected")
