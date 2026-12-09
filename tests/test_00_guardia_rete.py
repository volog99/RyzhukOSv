"""Installa la guardia di rete quando `unittest discover` importa i test (sotto pytest non fa nulla)."""

try:
    import guardia_rete
except ImportError:  # pytest importa i test come pacchetto `tests`
    from tests import guardia_rete

guardia_rete.install_unittest()
