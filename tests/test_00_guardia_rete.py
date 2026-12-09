"""Installa la guardia di rete quando `unittest discover` importa i test (sotto pytest non fa nulla)."""

try:
    import guardia_rete
except ImportError:  # pytest importa i test come pacchetto `tests`
    from tests import guardia_rete

guardia_rete.install_unittest()

# Niente scarico dell'encoding di tiktoken da un host esterno: si usa il rapporto prudente di `hub`.
try:
    from ryzhuk_os import hub as _hub

    _hub._ENCODER = False
except Exception:  # noqa: BLE001 - se hub non si importa lo diranno i test suoi
    pass
