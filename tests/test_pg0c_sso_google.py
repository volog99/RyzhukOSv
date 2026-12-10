"""PG0c-2: SSO con token endpoint su un host diverso dall'issuer (Google).

Tutto finto: la discovery e la POST al token endpoint sono sostituite, niente rete.
"""

from __future__ import annotations

import pytest

from ryzhuk_os import sso

GOOGLE = "https://accounts.google.com"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"


def _google_doc(**changes):
    doc = {
        "issuer": GOOGLE,
        "authorization_endpoint": GOOGLE + "/o/oauth2/v2/auth",
        "token_endpoint": GOOGLE_TOKEN,
        "jwks_uri": "https://www.googleapis.com/oauth2/v3/certs",
    }
    doc.update(changes)
    return doc


class FakeHttp:
    """Sostituisce httpx.get (discovery) e httpx.post (token) e registra le chiamate."""

    def __init__(self):
        self.documents: dict = {}
        self.gets: list = []
        self.posts: list = []

    def get(self, url, **kwargs):
        self.gets.append((url, kwargs))
        document = self.documents[url]

        class Response:
            def raise_for_status(self):
                return None

            def json(self):
                return dict(document)

        return Response()

    def post(self, url, **kwargs):
        self.posts.append((url, kwargs))

        class Response:
            def raise_for_status(self):
                return None

            def json(self):
                return {"id_token": "finto"}

        return Response()


@pytest.fixture
def http(monkeypatch):
    fake = FakeHttp()
    monkeypatch.setattr(sso.httpx, "get", fake.get)
    monkeypatch.setattr(sso.httpx, "post", fake.post)
    monkeypatch.delenv("RYZHUK_OS_OIDC_TOKEN_HOST", raising=False)
    return fake


def _publish(http, issuer, document):
    http.documents[issuer.rstrip("/") + "/.well-known/openid-configuration"] = document


def _login(issuer, configured_issuer=None):
    config = sso.discover(issuer)
    return sso.exchange(
        config,
        "client1",
        "SEGRETO-FINTO",
        "codice",
        "http://localhost/cb",
        issuer=configured_issuer or issuer,
    )


def test_google_finto_accettato(http):
    _publish(http, GOOGLE, _google_doc())
    assert _login(GOOGLE) == {"id_token": "finto"}
    assert [url for url, _ in http.posts] == [GOOGLE_TOKEN]


def test_google_con_barra_finale_nell_issuer(http):
    _publish(http, GOOGLE, _google_doc(issuer=GOOGLE + "/"))
    assert _login(GOOGLE + "/") == {"id_token": "finto"}
    assert len(http.posts) == 1


def test_issuer_dall_ambiente(http, monkeypatch):
    monkeypatch.setenv("RYZHUK_OS_OIDC_ISSUER", GOOGLE)
    monkeypatch.setenv("RYZHUK_OS_OIDC_CLIENT_ID", "client1")
    monkeypatch.setenv("RYZHUK_OS_OIDC_CLIENT_SECRET", "SEGRETO-FINTO")
    _publish(http, GOOGLE, _google_doc())
    config = sso.discover(GOOGLE)
    assert sso.exchange(config, "client1", "SEGRETO-FINTO", "codice", "http://x/cb")
    assert [url for url, _ in http.posts] == [GOOGLE_TOKEN]


@pytest.mark.parametrize(
    "document_issuer",
    [
        "https://evil.example.net",
        "https://accounts.google.com.evil.net",
        "https://Accounts.google.com",
        "https://accounts.google.com/altro",
        "http://accounts.google.com",
        "",
        None,
    ],
)
def test_host_estraneo_rifiutato_se_il_documento_non_e_dell_issuer(http, document_issuer):
    document = _google_doc(issuer=document_issuer)
    if document_issuer is None:
        del document["issuer"]
    _publish(http, GOOGLE, document)
    with pytest.raises(ValueError) as caught:
        _login(GOOGLE)
    assert http.posts == []
    assert "SEGRETO-FINTO" not in str(caught.value)


def test_documento_di_un_altro_issuer_rifiutato(http):
    """Il documento e' coerente con se stesso ma l'issuer configurato e' un altro."""
    _publish(http, "https://evil.example.net", _google_doc(issuer="https://evil.example.net"))
    with pytest.raises(ValueError):
        _login("https://evil.example.net", configured_issuer=GOOGLE)
    assert http.posts == []


def test_token_endpoint_in_http_rifiutato(http):
    _publish(http, GOOGLE, _google_doc(token_endpoint="http://oauth2.googleapis.com/token"))
    with pytest.raises(ValueError):
        _login(GOOGLE)
    assert http.posts == []


def test_issuer_in_http_con_token_su_altro_host_rifiutato(http):
    issuer = "http://accounts.example.com"
    _publish(http, issuer, _google_doc(issuer=issuer))
    with pytest.raises(ValueError):
        _login(issuer)
    assert http.posts == []


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://user@oauth2.googleapis.com/token",
        "https://user:pw@oauth2.googleapis.com/token",
        "https://:pw@oauth2.googleapis.com/token",
        "https://accounts.google.com@oauth2.googleapis.com/token",
    ],
)
def test_userinfo_nell_url_rifiutato(http, endpoint):
    _publish(http, GOOGLE, _google_doc(token_endpoint=endpoint))
    with pytest.raises(ValueError):
        _login(GOOGLE)
    assert http.posts == []


def test_userinfo_nell_issuer_rifiutato(http):
    issuer = "https://user@accounts.google.com"
    _publish(http, issuer, _google_doc(issuer=issuer))
    with pytest.raises(ValueError):
        _login(issuer)
    assert http.posts == []


# -- riserva: RYZHUK_OS_OIDC_TOKEN_HOST ---------------------------------------


@pytest.mark.parametrize(
    ("declared", "endpoint"),
    [
        ("tokens.example.org", "https://tokens.example.org/token"),
        ("TOKENS.example.org", "https://tokens.example.org/token"),
        ("https://tokens.example.org", "https://tokens.example.org/oauth/token"),
        ("tokens.example.org:8443", "https://tokens.example.org:8443/token"),
        (" tokens.example.org ", "https://tokens.example.org:443/token"),
    ],
)
def test_riserva_host_dichiarato_accettato(http, monkeypatch, declared, endpoint):
    monkeypatch.setenv("RYZHUK_OS_OIDC_TOKEN_HOST", declared)
    # documento senza issuer: passa solo per la riserva
    document = _google_doc(token_endpoint=endpoint)
    del document["issuer"]
    _publish(http, GOOGLE, document)
    assert _login(GOOGLE) == {"id_token": "finto"}
    assert [url for url, _ in http.posts] == [endpoint]


@pytest.mark.parametrize(
    ("declared", "endpoint"),
    [
        ("tokens.example.org", "http://tokens.example.org/token"),
        ("http://tokens.example.org", "http://tokens.example.org/token"),
        ("tokens.example.org", "https://altro.example.org/token"),
        ("tokens.example.org", "https://tokens.example.org:8443/token"),
        ("tokens.example.org", "https://tokens.example.org.evil.net/token"),
        ("tokens.example.org", "https://user@tokens.example.org/token"),
        ("user@tokens.example.org", "https://user@tokens.example.org/token"),
        ("ftp://tokens.example.org", "https://tokens.example.org/token"),
        ("", "https://tokens.example.org/token"),
        ("   ", "https://tokens.example.org/token"),
    ],
)
def test_riserva_rifiutata(http, monkeypatch, declared, endpoint):
    monkeypatch.setenv("RYZHUK_OS_OIDC_TOKEN_HOST", declared)
    document = _google_doc(token_endpoint=endpoint)
    del document["issuer"]
    _publish(http, GOOGLE, document)
    with pytest.raises(ValueError):
        _login(GOOGLE)
    assert http.posts == []


def test_riserva_non_viene_dalla_configurazione(http):
    """Un campo nel documento o nella configurazione non vale come riserva."""
    document = _google_doc(
        issuer="https://evil.example.net",
        token_endpoint="https://tokens.example.org/token",
        RYZHUK_OS_OIDC_TOKEN_HOST="tokens.example.org",
        token_host="tokens.example.org",
    )
    _publish(http, GOOGLE, document)
    with pytest.raises(ValueError):
        _login(GOOGLE)
    assert http.posts == []


# -- niente redirect ---------------------------------------------------------


def test_discovery_e_scambio_non_seguono_redirect(http):
    _publish(http, GOOGLE, _google_doc())
    _login(GOOGLE)
    http.documents["https://www.googleapis.com/oauth2/v3/certs"] = {"keys": []}
    sso.fetch_jwks(_google_doc())
    assert http.gets and http.posts
    for _url, kwargs in http.gets + http.posts:
        assert kwargs.get("follow_redirects") is False
