from ryzhuk_os.structured_output import validate


def test_valid_schema():
    assert validate({"answer": "ok"}, {"type": "object", "required": ["answer"]}).valid


def test_invalid_result():
    assert not validate(
        {"answer": 1}, {"type": "object", "properties": {"answer": {"type": "string"}}}
    ).valid


def test_size_limit():
    assert not validate("x" * 100, {"type": "string"}, max_bytes=10).valid
