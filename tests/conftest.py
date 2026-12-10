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


def _egress_isolato(data_dir) -> None:
    from ryzhuk_os import egress

    egress.configure(store=None, roots=lambda: [], data_dir=data_dir)  # azzera anche le cache


@pytest.fixture(scope="session")
def _egress_data_finta(tmp_path_factory):
    return tmp_path_factory.mktemp("egress-data")


@pytest.fixture(autouse=True)
def _egress_senza_repo(_egress_data_finta):
    """Il filtro d'uscita non legge la `data/` vera e non percorre il repo.

    Ogni test parte con un filtro senza archivio, senza radici e con una
    `data/` temporanea vuota; chi prova il filtro lo configura da se'.
    """
    _egress_isolato(_egress_data_finta)
    yield
    _egress_isolato(_egress_data_finta)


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
