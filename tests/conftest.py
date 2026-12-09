"""Guardia di rete per pytest; la logica sta in `guardia_rete.py` (condivisa con unittest)."""

import sys

import pytest

from tests.guardia_rete import install, messaggio_tentativi, tentativi, uninstall

try:
    from ryzhuk_os import hub as _hub

    _hub._ENCODER = False  # niente scarico di tiktoken da un host esterno
except Exception:  # noqa: BLE001
    pass

sys._ryzhuk_pytest = True  # segnale per `install_unittest`: qui provvede la fixture


@pytest.fixture(autouse=True)
def _nessuna_rete():
    install()
    tentativi.clear()
    yield
    problema = messaggio_tentativi()
    tentativi.clear()
    uninstall()
    if problema:
        pytest.fail(problema, pytrace=False)
