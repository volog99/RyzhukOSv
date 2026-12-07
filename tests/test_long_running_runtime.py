from ryzhuk_os.long_running_runtime import (
    CheckpointKind,
    DurableFact,
    InMemoryCheckpointStore,
    LongRunningRuntime,
)


def test_resume_uses_compact_checkpoint_not_transcript():
    runtime = LongRunningRuntime(checkpoint_every_steps=3)
    saved = runtime.save(
        mission_id="m1",
        work_order_id="w1",
        sequence=1,
        kind=CheckpointKind.PROGRESS,
        objective="finish orchestration",
        state="working",
        completed=("prompt layer",),
        next_actions=("scheduler",),
        durable_facts=(DurableFact("api", "stable", "repo://api"),),
        artifact_refs=("artifact://a",),
        context_refs=("repo://context",),
        summary="A" * 5000,
        token_spent=1200,
    )
    assert len(saved.summary) == 1200
    prompt = runtime.resume_prompt("m1", "w1")
    assert "finish orchestration" in prompt
    assert "artifact://a" in prompt
    assert "Completed: prompt layer" in prompt
    assert "Next actions: scheduler" in prompt
    assert "api: stable [repo://api]" in prompt
    assert "5000" not in prompt


def test_checkpoint_schedule_and_forced_events():
    runtime = LongRunningRuntime(checkpoint_every_steps=5)
    assert not runtime.should_checkpoint(4)
    assert runtime.should_checkpoint(5)
    assert runtime.should_checkpoint(1, CheckpointKind.BLOCKED)


def test_fact_deduplication_keeps_latest_valid_fact():
    facts = (
        DurableFact("x", "old", "a"),
        DurableFact("x", "new", "b"),
        DurableFact("expired", "bad", "c", expires_at=0),
    )
    result = LongRunningRuntime.dedupe_facts(facts)
    assert result == (facts[1],)


def test_store_rejects_non_monotonic_checkpoint_sequence():
    store = InMemoryCheckpointStore()
    runtime = LongRunningRuntime(store)
    runtime.save(
        mission_id="m",
        work_order_id="w",
        sequence=1,
        kind=CheckpointKind.START,
        objective="o",
        state="working",
    )
    try:
        runtime.save(
            mission_id="m",
            work_order_id="w",
            sequence=1,
            kind=CheckpointKind.PROGRESS,
            objective="o",
            state="working",
        )
    except ValueError:
        pass
    else:
        raise AssertionError("expected monotonic checkpoint failure")


def test_checkpoint_hash_is_stable_when_a_fact_expires(monkeypatch):
    runtime = LongRunningRuntime()
    monkeypatch.setattr("ryzhuk_os.long_running_runtime.time.time", lambda: 10.0)
    saved = runtime.save(
        mission_id="m",
        work_order_id="w",
        sequence=1,
        kind=CheckpointKind.HANDOFF,
        objective="Review the guide",
        state="working",
        durable_facts=(DurableFact("note", "draft", "repo://guide", expires_at=100.0),),
    )
    before = saved.with_hash().state_hash
    monkeypatch.setattr("ryzhuk_os.long_running_runtime.time.time", lambda: 200.0)
    assert saved.with_hash().state_hash == before
    assert "repo://guide" not in runtime.resume_prompt("m", "w")
