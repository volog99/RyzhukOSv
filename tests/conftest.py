# Idea da SearchJob (backend/tests/conftest.py, `_no_real_network`); codice riscritto, nessuna riga copiata.
"""Guardia di rete: nessun test esce dal PC. Nessuna eccezione, nessun marker."""

import ipaddress
import socket

import pytest

_NOMI_LOCALI = {"localhost", "localhost.localdomain", "ip6-localhost"}


class RetePrivataVietata(AssertionError):
    pass


def _host_locale(host):
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    if host in (None, ""):
        return True
    host = str(host).split("%", 1)[0].strip("[]")
    if host.lower() in _NOMI_LOCALI:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_loopback


def _controlla(indirizzo):
    # Socket unix: indirizzo str/bytes/path, non una tupla.
    if not isinstance(indirizzo, tuple) or not indirizzo:
        return
    if not _host_locale(indirizzo[0]):
        raise RetePrivataVietata(
            f"Connessione di rete bloccata nei test: {indirizzo[0]!r}. "
            "I test non usano la rete: serve un finto."
        )


@pytest.fixture(autouse=True)
def _nessuna_rete(monkeypatch):
    connect = socket.socket.connect
    connect_ex = socket.socket.connect_ex
    getaddrinfo = socket.getaddrinfo

    def connect_guardato(self, indirizzo):
        _controlla(indirizzo)
        return connect(self, indirizzo)

    def connect_ex_guardato(self, indirizzo):
        _controlla(indirizzo)
        return connect_ex(self, indirizzo)

    def getaddrinfo_guardato(host, *args, **kwargs):
        _controlla((host,))
        return getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect_guardato)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex_guardato)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo_guardato)
