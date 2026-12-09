import pytest

from ryzhuk_os import safe_http


def test_rejects_loopback_and_private_addresses(monkeypatch):
    def fake_getaddrinfo(host, port, **kwargs):
        return [(0, 0, 0, "", ("127.0.0.1", port))]

    monkeypatch.setattr(safe_http.socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(safe_http.UnsafeUrl):
        safe_http.validate_url("http://example.test")


def test_rejects_private_literal_address(monkeypatch):
    monkeypatch.setattr(
        safe_http.socket,
        "getaddrinfo",
        lambda host, port, **kwargs: [(0, 0, 0, "", (host, port))],
    )
    with pytest.raises(safe_http.UnsafeUrl):
        safe_http.validate_url("http://10.0.0.1/secret")


def test_rejects_non_http_schemes():
    with pytest.raises(safe_http.UnsafeUrl):
        safe_http.validate_url("file:///etc/passwd")


def test_rechecks_redirect_destination(monkeypatch):
    monkeypatch.setattr(
        safe_http.socket,
        "getaddrinfo",
        lambda host, port, **kwargs: [(0, 0, 0, "", ("93.184.216.34", port))],
    )

    class FakeResponse:
        is_redirect = True
        headers = {"location": "http://10.0.0.1/internal"}

        @property
        def content(self):
            return b""

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, headers=None):
            return FakeResponse()

    monkeypatch.setattr(safe_http.httpx, "Client", lambda **kwargs: FakeClient())

    with pytest.raises(safe_http.UnsafeUrl):
        safe_http.get("https://example.test/")


def test_allowed_ip_is_false_for_metadata_and_private_ranges():
    for address in ("169.254.169.254", "192.168.1.10", "::1"):
        assert not safe_http._allowed_ip(address)
    assert safe_http._allowed_ip("93.184.216.34")


def test_sandbox_mode_fails_closed(monkeypatch, tmp_path):
    from ryzhuk_os import sandbox, tools

    def unavailable(parts, cwd, strict=False):
        assert strict is True
        raise sandbox.SandboxUnavailable("Docker unavailable")

    monkeypatch.setattr(tools.sandbox, "wrap", unavailable)
    with pytest.raises(sandbox.SandboxUnavailable):
        tools.run("python -V", str(tmp_path), sandboxed=True)


def test_post_rejects_redirect(monkeypatch):
    monkeypatch.setattr(
        safe_http.socket,
        "getaddrinfo",
        lambda host, port, **kwargs: [(0, 0, 0, "", ("93.184.216.34", port))],
    )

    class FakeResponse:
        is_redirect = True

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(safe_http.httpx, "Client", lambda **kwargs: FakeClient())
    with pytest.raises(safe_http.UnsafeUrl):
        safe_http.post("https://example.test/", json={"x": 1})
