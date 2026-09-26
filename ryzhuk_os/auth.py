"""Autenticazione: password e token di sessione.

Niente dipendenze: le password si conservano con PBKDF2 (sale casuale, HMAC
SHA-256), i token di sessione con `secrets`. Chi verifica lo fa in tempo
costante, cosi' il confronto non rivela quanti caratteri erano giusti.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

ITERATIONS = 200_000


def hash_password(password: str) -> str:
    """Una password in un'unica stringa `sale$digest`, pronta per il database."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), ITERATIONS
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    """Vero se `password` e' quella che ha prodotto `stored`."""
    try:
        salt, digest = stored.split("$", 1)
    except (ValueError, AttributeError):
        return False
    check = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), ITERATIONS
    ).hex()
    return hmac.compare_digest(check, digest)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Il token ridotto a un digest: nel database non resta mai in chiaro."""
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()
