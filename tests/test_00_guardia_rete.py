"""Installa la guardia di rete quando `unittest discover` importa i test (sotto pytest non fa nulla)."""

try:
    import _guardia_rete
except ImportError:  # pytest importa i test come pacchetto `tests`
    from tests import _guardia_rete

_guardia_rete.install_unittest()
