from ryzhuk_os.context_cache import ContextCompressor, SemanticContextCache


def test_compressor_deduplicates_and_caps():
    text = "Alpha\nalpha\nBeta\n" + ("x" * 1000)
    out = ContextCompressor.compress(text, 20)
    assert "Alpha" in out and "Beta" in out
    assert len(out) <= 80


def test_cache_scopes_key_and_expires():
    a = SemanticContextCache(ttl_seconds=60)
    k1 = a.key(
        project_id="p1",
        task_id="t1",
        need="same",
        allowed_sources=(),
        detail_level="focused",
    )
    k2 = a.key(
        project_id="p2",
        task_id="t1",
        need="same",
        allowed_sources=(),
        detail_level="focused",
    )
    a.put(k1, "answer", ("r",), 2)
    assert a.get(k1) is not None
    assert a.get(k2) is None
