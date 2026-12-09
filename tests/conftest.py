"""Guardia di rete per pytest; la logica sta in `_guardia_rete.py` (condivisa con unittest)."""

import pytest

from tests._guardia_rete import install, messaggio_tentativi, tentativi, uninstall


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
