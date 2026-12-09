import os
import socket
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import pytest

from tests.guardia_rete import RetePrivataVietata, controlla, tentativi

TESTS = Path(__file__).resolve().parent


def _bloccata(chiamata):
    with pytest.raises(RetePrivataVietata, match="Connessione di rete bloccata"):
        chiamata()
    assert tentativi
    tentativi.clear()  # il blocco era atteso: non far fallire il teardown


def test_ip_pubblico_bloccato_con_messaggio_italiano():
    s = socket.socket()
    try:
        _bloccata(lambda: s.connect(("203.0.113.7", 80)))
        _bloccata(lambda: s.connect_ex(("203.0.113.7", 80)))
    finally:
        s.close()


def test_udp_e_risoluzione_nomi_bloccati():
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        _bloccata(lambda: u.sendto(b"x", ("203.0.113.7", 53)))
    finally:
        u.close()
    _bloccata(lambda: socket.create_connection(("esempio.invalid", 80), timeout=1))
    _bloccata(lambda: socket.getaddrinfo("esempio.invalid", 80))
    _bloccata(lambda: socket.gethostbyname("esempio.invalid"))
    _bloccata(lambda: socket.gethostbyname_ex("esempio.invalid"))
    _bloccata(lambda: socket.gethostbyaddr("203.0.113.7"))
    _bloccata(lambda: socket.getnameinfo(("203.0.113.7", 80), 0))
    _bloccata(lambda: socket.getfqdn("esempio.invalid"))


@pytest.mark.parametrize(
    "host,bloccato",
    [
        ("::ffff:8.8.8.8", True),
        ("0.0.0.0", True),
        ("::ffff:127.0.0.1", False),
        ("::1", False),
        ("127.0.0.5", False),
        ("localhost", False),
    ],
)
def test_classificazione_host(host, bloccato):
    if bloccato:
        _bloccata(lambda: controlla((host, 80)))
    else:
        controlla((host, 80))
        assert not tentativi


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
        c = socket.socket(socket.AF_UNIX)
        try:
            srv.bind(p)
            srv.listen(1)
            c.connect(p)
        finally:
            c.close()
            srv.close()


def test_guardia_attiva_sotto_unittest_discover():
    """Come in CI: `python -m unittest discover`, senza conftest, anche con l'errore inghiottito."""
    with tempfile.TemporaryDirectory() as d:
        dest = Path(d)
        (dest / "test_00_guardia_rete.py").write_text(
            (TESTS / "test_00_guardia_rete.py").read_text(encoding="utf-8"), encoding="utf-8"
        )
        (dest / "a_sotto").mkdir()
        (dest / "a_sotto" / "__init__.py").write_text("", encoding="utf-8")
        (dest / "a_sotto" / "test_importa_pytest.py").write_text(
            "import pytest  # noqa: F401" + chr(10), encoding="utf-8"
        )
        (dest / "test_finto.py").write_text(
            textwrap.dedent(
                """
                import socket
                import unittest


                class Finto(unittest.TestCase):
                    def test_rete(self):
                        try:
                            socket.socket().connect(("203.0.113.7", 80))
                        except Exception:
                            pass
                """
            ),
            encoding="utf-8",
        )
        env = dict(os.environ, PYTHONPATH=str(TESTS))
        out = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", d],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )
    assert out.returncode != 0, out.stderr
    assert "tentato connessioni di rete" in out.stderr
