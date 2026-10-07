"""_WinPty.write con un modulo `winpty` finto: compatibilita' pywinpty 3.x (str) e 2.x (bytes)."""

from __future__ import annotations

import sys
import types
import unittest
from unittest import mock

from ryzhuk_os.terminal import _WinPty


def _fake_winpty(accepts: type) -> tuple[types.ModuleType, list]:
    received: list = []

    class FakeProc:
        def write(self, data):
            if not isinstance(data, accepts):
                raise TypeError(f"argument 'to_write': {
                        type(data).__name__!r} object")
            received.append(data)

    class FakePtyProcess:
        @staticmethod
        def spawn(argv, cwd=None, dimensions=None):
            return FakeProc()

    module = types.ModuleType("winpty")
    module.PtyProcess = FakePtyProcess  # type: ignore[attr-defined]
    return module, received


def _make(accepts: type) -> tuple[_WinPty, list]:
    module, received = _fake_winpty(accepts)
    with mock.patch.dict(sys.modules, {"winpty": module}):
        pty = _WinPty(["cmd"], None, 80, 24)
    return pty, received


class TestWinPtyWrite(unittest.TestCase):
    def test_pywinpty3_accetta_solo_str_e_riceve_testo_decodificato(self):
        pty, received = _make(str)
        pty.write("ciao è\r".encode())
        self.assertEqual(received, ["ciao è\r"])

    def test_pywinpty2_accetta_solo_bytes_ripiego_su_bytes(self):
        pty, received = _make(bytes)
        pty.write(b"dir\r")
        self.assertEqual(received, [b"dir\r"])

    def test_byte_non_validi_non_sollevano_eccezioni(self):
        pty, received = _make(str)
        pty.write(b"a\xff\xfeb")
        self.assertEqual(received, ["a��b"])

    def test_invio_normalizzato_a_cr(self):
        casi = [
            (b"exit\n", "exit\r"),
            (b"a\r\nb\n", "a\rb\r"),
            (b"x\r", "x\r"),
        ]
        for dati, atteso in casi:
            with self.subTest(dati=dati):
                pty, received = _make(str)
                pty.write(dati)
                self.assertEqual(received, [atteso])

    def test_ripiego_su_bytes_riceve_dati_normalizzati(self):
        pty, received = _make(bytes)
        pty.write(b"a\r\nb\n")
        self.assertEqual(received, [b"a\rb\r"])


if __name__ == "__main__":
    unittest.main()
