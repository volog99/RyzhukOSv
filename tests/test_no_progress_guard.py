from ryzhuk_os.no_progress_guard import NoProgressGuard, state_digest


def test_digest_is_stable_for_mapping_order():
    assert state_digest({"b": 2, "a": 1}) == state_digest({"a": 1, "b": 2})


def test_guard_stops_after_repeated_unchanged_state():
    guard = NoProgressGuard(max_unchanged=2)
    assert not guard.observe({"step": 1}).should_stop
    assert not guard.observe({"step": 1}).should_stop
    assert guard.observe({"step": 1}).should_stop


def test_changed_state_resets_unchanged_streak():
    guard = NoProgressGuard(max_unchanged=2)
    guard.observe({"step": 1})
    guard.observe({"step": 1})
    decision = guard.observe({"step": 2})
    assert not decision.should_stop
    assert decision.unchanged_streak == 0


def test_explicit_progress_resets_streak():
    guard = NoProgressGuard(max_unchanged=2)
    guard.observe({"step": 1})
    guard.observe({"step": 1})
    decision = guard.observe({"step": 1}, progress=True)
    assert not decision.should_stop
    assert decision.unchanged_streak == 0


def test_invalid_limit_rejected():
    try:
        NoProgressGuard(max_unchanged=0)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
