"""Safe outbound HTTP for URLs supplied by users, agents, or remote documents.

This module is intentionally small and centralized: untrusted URL fetches must
not be able to reach loopback, private, link-local, multicast, or metadata
addresses, including after redirects or DNS resolution.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx

MAX_REDIRECTS = 5
MAX_RESPONSE_BYTES = 10 * 1024 * 1024


class UnsafeUrl(ValueError):
    """The destination is not safe for an untrusted outbound request."""


def _allowed_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _resolve_public(hostname: str, port: int) -> None:
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as error:
        raise UnsafeUrl(f"impossibile risolvere {hostname}") from error
    if not infos:
        raise UnsafeUrl(f"nessun indirizzo per {hostname}")
    for info in infos:
        address = info[4][0]
        if not _allowed_ip(str(address)):
            raise UnsafeUrl(f"destinazione non consentita: {hostname} -> {address}")


def validate_url(url: str) -> str:
    """Validate a URL and resolve its hostname before the request."""
    parsed = urlparse(str(url).strip())
    if parsed.scheme not in {"http", "https"}:
        raise UnsafeUrl("sono consentiti solo URL http e https")
    if not parsed.hostname:
        raise UnsafeUrl("URL senza hostname")
    if parsed.username or parsed.password:
        raise UnsafeUrl("URL con credenziali incorporati non consentito")
    port = parsed.port
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    _resolve_public(parsed.hostname, port)
    return parsed.geturl()


def post(
    url: str,
    *,
    json: object | None = None,
    content: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
) -> httpx.Response:
    """POST sicuro: controlla la destinazione prima di inviare dati."""
    current = validate_url(url)
    with httpx.Client(follow_redirects=False, timeout=timeout) as client:
        response = client.post(current, json=json, content=content, headers=headers)
        if response.is_redirect:
            raise UnsafeUrl("redirect non consentito per POST")
        return response


def get(
    url: str,
    *,
    timeout: float = 20.0,
    headers: dict[str, str] | None = None,
    max_bytes: int = MAX_RESPONSE_BYTES,
) -> httpx.Response:
    """GET sicuro, con controllo della destinazione a ogni redirect."""
    current = validate_url(url)
    with httpx.Client(follow_redirects=False, timeout=timeout) as client:
        for _ in range(MAX_REDIRECTS + 1):
            response = client.get(current, headers=headers)
            if response.is_redirect:
                location = response.headers.get("location")
                if not location:
                    raise UnsafeUrl("redirect senza destinazione")
                current = validate_url(urljoin(current, location))
                continue
            content_length = response.headers.get("content-length")
            if content_length and int(content_length) > max_bytes:
                raise ValueError("risposta HTTP troppo grande")
            if len(response.content) > max_bytes:
                raise ValueError("risposta HTTP troppo grande")
            return response
    raise UnsafeUrl("troppi redirect")
