"""T-008b, punto 2: l'avvio vero (importare `ryzhuk_os.server`) semina il
registro reale se e' ancora vuoto — nessuna chiamata manuale a parte.

L'import di `ryzhuk_os.server` resta in cache in `sys.modules` per il resto
del processo di test: un altro modulo che si aspetta un import vergine dello
stesso modulo (per esempio i test nel browser, che si isolano scambiando
`store.Store` PRIMA di importare `ryzhuk_os.server`) troverebbe altrimenti la
copia gia' importata qui, con la STORE reale gia' agganciata — il loro trucco
di isolamento non avrebbe alcun effetto. Per questo il modulo viene tolto da
`sys.modules` a fine test, cosi' il prossimo che lo importa lo fa da capo."""

from __future__ import annotations

import importlib
import sys
import unittest

from ryzhuk_os import behavior_profiles as bp


class TestRealStartupSeedsTheRegistry(unittest.TestCase):
    def tearDown(self):
        # Non lasciare `ryzhuk_os.server` in cache: chi lo importa dopo di
        # noi deve ottenere un modulo vergine, non questa istanza gia' legata
        # ai dati reali. Togliere la voce da sys.modules non basta: il
        # pacchetto `ryzhuk_os` tiene comunque `server` come proprio
        # attributo dopo il primo import, e `from ryzhuk_os import server`
        # lo restituirebbe senza reimportare nulla.
        sys.modules.pop("ryzhuk_os.server", None)
        import ryzhuk_os as _pkg

        if hasattr(_pkg, "server"):
            delattr(_pkg, "server")
        super().tearDown()

    def test_importing_the_server_module_seeds_the_real_registry(self):
        importlib.import_module("ryzhuk_os.server")
        for profile_id in bp.PREDEFINED_PROFILE_IDS:
            self.assertIsNotNone(
                bp.get_profile(profile_id),
                f"{profile_id} doveva essere seminato all'avvio",
            )


if __name__ == "__main__":
    unittest.main()
