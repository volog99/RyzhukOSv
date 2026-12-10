"""SSO: entra con il tuo provider OIDC (Google, GitHub, Keycloak, ...).

Configurazione via variabili d'ambiente, cosi' il segreto non finisce mai nel
database:

    RYZHUK_OS_OIDC_ISSUER          es. https://accounts.google.com
    RYZHUK_OS_OIDC_CLIENT_ID       l'identificativo dell'app
    RYZHUK_OS_OIDC_CLIENT_SECRET   il segreto dell'app
    RYZHUK_OS_OIDC_REDIRECT_URI    facoltativo (default http://localhost:<porta>/api/sso/callback)
    RYZHUK_OS_OIDC_TOKEN_HOST      facoltativo, riserva: host (solo https, es.
                                   oauth2.googleapis.com o host:porta) a cui e'
                                   ammesso mandare il segreto anche se la discovery
                                   non lo attesta; serve solo con provider anomali

Il segreto va al token endpoint solo se e' sullo stesso host dell'issuer, oppure
(in https) se lo pubblica la discovery di quell'issuer (Google: accounts.google.com
-> oauth2.googleapis.com), oppure se e' l'host della riserva. Vedi
`token_endpoint_for`.

Il flusso e' quello standard: authorize -> code -> token -> id_token verificato.
Niente dipendenze oltre a `cryptography` e `httpx`, gia' richieste.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from urllib.parse import urlencode, urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

SCOPE = "openid email profile"


def configured() -> dict | None:
    """La configurazione letta dall'ambiente, o None se manca un pezzo."""
    issuer = os.environ.get("RYZHUK_OS_OIDC_ISSUER", "").strip()
    client_id = os.environ.get("RYZHUK_OS_OIDC_CLIENT_ID", "").strip()
    client_secret = os.environ.get("RYZHUK_OS_OIDC_CLIENT_SECRET", "").strip()
    if not (issuer and client_id and client_secret):
        return None
    return {"issuer": issuer, "clientId": client_id, "clientSecret": client_secret}


def discover(issuer: str) -> dict:
    """La OpenID configuration dell'issuer, dal percorso standard."""
    url = issuer.rstrip("/") + "/.well-known/openid-configuration"
    response = httpx.get(url, timeout=15, follow_redirects=False)
    response.raise_for_status()
    config = response.json()
    if not config.get("authorization_endpoint") or not config.get("token_endpoint"):
        raise ValueError("configurazione OIDC incompleta")
    return config


def authorization_url(
    config: dict, client_id: str, redirect_uri: str, state: str, nonce: str
) -> str:
    """L'URL a cui mandare il browser per far autenticare l'utente."""
    query = urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": SCOPE,
            "state": state,
            "nonce": nonce,
        }
    )
    return config["authorization_endpoint"] + "?" + query


_DEFAULT_PORTS = {"https": 443, "http": 80}


def _origin(url: str) -> tuple[str, str, int] | None:
    """Schema, host (minuscolo) e porta effettiva di un URL, o None se non valido."""
    try:
        parts = urlsplit((url or "").strip())
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in _DEFAULT_PORTS or not parts.hostname or parts.username is not None:
        return None
    return scheme, parts.hostname.lower(), port or _DEFAULT_PORTS[scheme]


def _declared_token_origin() -> tuple[str, str, int] | None:
    """L'host della riserva `RYZHUK_OS_OIDC_TOKEN_HOST`, solo https; None se assente o non valido.

    Si legge solo dall'ambiente: mai dal documento di discovery, dal client o dal database.
    """
    value = os.environ.get("RYZHUK_OS_OIDC_TOKEN_HOST", "").strip()
    if not value:
        return None
    if "://" not in value:
        value = "https://" + value
    origin = _origin(value)
    if origin is None or origin[0] != "https":
        return None
    return origin


def _published_by_issuer(config: dict, issuer: str) -> bool:
    """Il documento di discovery dichiara proprio l'issuer configurato (OIDC Discovery 4.3).

    Confronto esatto, a meno della barra finale.
    """
    published = config.get("issuer")
    if not isinstance(published, str) or not published.strip():
        return False
    return published.strip().rstrip("/") == issuer.strip().rstrip("/")


def token_endpoint_for(config: dict, issuer: str) -> str:
    """Il token endpoint a cui si puo' mandare il segreto (PG0b B13, PG0c-2).

    Il documento di discovery si scarica dalla rete: se indicasse un host qualunque,
    `client_secret` e `code` andrebbero li'. L'endpoint e' ammesso se:
    - ha schema, host e porta effettiva dell'issuer delle variabili d'ambiente;
    - oppure e' in https, l'issuer configurato e' in https e il documento dichiara
      come `issuer` proprio quello configurato (caso Google);
    - oppure e' in https sull'host della riserva `RYZHUK_OS_OIDC_TOKEN_HOST`.
    Altrimenti si alza ValueError prima di qualunque POST.

    Nel secondo caso la garanzia e' il TLS: `config` deve essere il documento che
    `discover` ha scaricato in https dall'issuer delle variabili d'ambiente, senza
    seguire redirect. Il confronto del campo `issuer` e' solo un controllo di
    coerenza: da solo non prova la provenienza di un `config` costruito altrove.
    """
    config = config or {}
    endpoint = config.get("token_endpoint") or ""
    if not isinstance(endpoint, str):
        endpoint = ""
    expected = _origin(issuer)
    if expected is None:
        raise ValueError("SSO: l'issuer configurato manca o non e' un indirizzo valido")
    found = _origin(endpoint)
    if found is None:
        raise ValueError("SSO: il token endpoint del provider manca o non e' un indirizzo valido")
    if found == expected:
        return endpoint.strip()
    if found[0] == "https" and expected[0] == "https" and _published_by_issuer(config, issuer):
        return endpoint.strip()
    if found[0] == "https" and found == _declared_token_origin():
        return endpoint.strip()
    raise ValueError(
        f"SSO: il token endpoint ({found[0]}://{found[1]}:{found[2]}) non e' sullo stesso "
        f"host dell'issuer configurato ({expected[0]}://{expected[1]}:{expected[2]}), "
        "non e' pubblicato in https dalla discovery di quell'issuer e non e' "
        "l'host di RYZHUK_OS_OIDC_TOKEN_HOST; il segreto non e' stato inviato"
    )


def exchange(
    config: dict,
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    issuer: str | None = None,
) -> dict:
    """Il code scambiato con i token al token endpoint.

    `issuer` e' quello configurato; se manca si legge dall'ambiente.
    """
    if issuer is None:
        issuer = (configured() or {}).get("issuer", "")
    response = httpx.post(
        token_endpoint_for(config, issuer or ""),
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "client_secret": client_secret,
        },
        timeout=15,
        follow_redirects=False,
    )
    response.raise_for_status()
    return response.json()


def fetch_jwks(config: dict) -> dict:
    url = config.get("jwks_uri")
    if not url:
        raise ValueError("il provider non pubblica jwks_uri")
    response = httpx.get(url, timeout=15, follow_redirects=False)
    response.raise_for_status()
    return response.json()


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64url_decode(data: str) -> bytes:
    padding_needed = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding_needed)


def alg_of(id_token: str) -> str:
    try:
        header = json.loads(_b64url_decode(id_token.split(".")[0]).decode())
    except (ValueError, IndexError):
        return ""
    return header.get("alg", "")


def kid_of(id_token: str) -> str:
    try:
        header = json.loads(_b64url_decode(id_token.split(".")[0]).decode())
    except (ValueError, IndexError):
        return ""
    return header.get("kid", "")


def jwks_to_pem(jwks: dict, kid: str | None = None) -> bytes:
    """La chiave pubblica RSA del JWKS, come PEM."""
    for jwk in jwks.get("keys", []):
        if kid and jwk.get("kid") != kid:
            continue
        if jwk.get("kty") == "RSA":
            n = int.from_bytes(_b64url_decode(jwk["n"]), "big")
            e = int.from_bytes(_b64url_decode(jwk["e"]), "big")
            key = rsa.RSAPublicNumbers(e, n).public_key()
            return key.public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
    raise ValueError("chiave JWKS non trovata")


def verify_id_token(
    id_token: str,
    client_id: str,
    issuer: str,
    nonce: str = "",
    secret: str | None = None,
    public_key_pem: bytes | None = None,
) -> dict:
    """Verifica firma e claims di un id_token, e restituisce i claims.

    Supporta HS256 (chiave condivisa = client_secret) e RS256 (chiave pubblica
    dal JWKS). Un token fuori forma, scaduto, firmato male o con iss/aud/nonce
    sbagliati alza ValueError.
    """
    parts = id_token.split(".")
    if len(parts) != 3:
        raise ValueError("id_token malformato")
    header_raw, payload_raw, signature_raw = parts
    header = json.loads(_b64url_decode(header_raw).decode())
    payload = json.loads(_b64url_decode(payload_raw).decode())
    signature = _b64url_decode(signature_raw)
    signing_input = (header_raw + "." + payload_raw).encode("utf-8")
    alg = header.get("alg")
    if alg == "HS256":
        if not secret:
            raise ValueError("manca il segreto per HS256")
        expected = hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(expected, signature):
            raise ValueError("firma non valida")
    elif alg == "RS256":
        if not public_key_pem:
            raise ValueError("manca la chiave pubblica per RS256")
        key = serialization.load_pem_public_key(public_key_pem)
        if not isinstance(key, rsa.RSAPublicKey):
            raise ValueError("chiave pubblica non RSA per RS256")
        key.verify(signature, signing_input, padding.PKCS1v15(), hashes.SHA256())
    else:
        raise ValueError("algoritmo non supportato: " + str(alg))

    if payload.get("exp") and time.time() > payload["exp"]:
        raise ValueError("id_token scaduto")
    if payload.get("iss") != issuer:
        raise ValueError("issuer errato")
    aud = payload.get("aud")
    if isinstance(aud, list):
        if client_id not in aud:
            raise ValueError("aud errato")
    elif aud != client_id:
        raise ValueError("aud errato")
    if nonce and payload.get("nonce") != nonce:
        raise ValueError("nonce errato")
    return payload


def username_from_claims(claims: dict) -> str:
    """Un identificativo stabile: username preferito, poi email, poi sub."""
    return (
        claims.get("preferred_username") or claims.get("email") or claims.get("sub") or ""
    ).strip()
