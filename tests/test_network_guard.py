import os
import socket
import tempfile

import pytest


def test_ip_pubblico_bloccato_con_messaggio_italiano():
    s = socket.socket()
    try:
        with pytest.raises(AssertionError, match="Connessione di rete bloccata"):
            s.connect(("203.0.113.7", 80))
        with pytest.raises(AssertionError):
            s.connect_ex(("203.0.113.7", 80))
    finally:
        s.close()


def test_create_connection_e_nomi_bloccati():
    with pytest.raises(AssertionError):
        socket.create_connection(("esempio.invalid", 80), timeout=1)
    with pytest.raises(AssertionError):
        socket.getaddrinfo("esempio.invalid", 80)


def test_localhost_resta_libero():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    try:
        c = socket.create_connection(srv.getsockname(), timeout=2)
        c.close()
        assert socket.getaddrinfo("localhost", 80)
    finally:
        srv.close()


def test_socket_unix_resta_libero():
    if not hasattr(socket, "AF_UNIX"):
        pytest.skip("AF_UNIX non disponibile")
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "s")
        srv = socket.socket(socket.AF_UNIX)
        srv.bind(p)
        srv.listen(1)
        c = socket.socket(socket.AF_UNIX)
        c.connect(p)
        c.close()
        srv.close()
