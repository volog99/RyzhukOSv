"""T-008b, punto 2: l'avvio vero (importare `ryzhuk_os.server`) semina il
registro reale se e' ancora vuoto — nessuna chiamata manuale a parte."""

from __future__ import annotations

import importlib
import unittest

from ryzhuk_os import behavior_profiles as bp


class TestRealStartupSeedsTheRegistry(unittest.TestCase):
    def test_importing_the_server_module_seeds_the_real_registry(self):
        importlib.import_module("ryzhuk_os.server")
        for profile_id in bp.PREDEFINED_PROFILE_IDS:
            self.assertIsNotNone(
                bp.get_profile(profile_id), f"{profile_id} doveva essere seminato all'avvio"
            )


if __name__ == "__main__":
    unittest.main()
