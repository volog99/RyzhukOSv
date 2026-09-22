"""La schermata di avvio: c'e', si spegne dal pannello, non si ripete."""

import sys
import unittest
import urllib.request
import xml.dom.minidom
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_agenthub import ServerCase  # noqa: E402

from agenthub import permissions  # noqa: E402

WEB = Path(__file__).resolve().parents[1] / "agenthub" / "web"
LOGO = WEB / "vendor" / "brand" / "ryzhukos-avvio.svg"


class TestSchermataAvvio(unittest.TestCase):

    def test_si_spegne_dal_pannello_ed_e_accesa_di_suo(self):
        riga = permissions.SETTINGS_BY_KEY["schermata_avvio"]
        self.assertEqual(riga["type"], "switch")
        self.assertIs(riga["default"], True)

    def test_il_logo_animato_e_un_svg_valido_e_rispetta_chi_riduce_le_animazioni(self):
        xml.dom.minidom.parse(str(LOGO))
        self.assertIn("prefers-reduced-motion", LOGO.read_text(encoding="utf-8"))

    def test_la_pagina_ha_tutte_le_guardie_contro_i_doppioni(self):
        pagina = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertEqual(pagina.count('id="avvio"'), 1)
        self.assertIn("hub.avvio.visto", pagina)          # una volta per scheda
        self.assertIn("BroadcastChannel", pagina)         # non se e' gia' aperto altrove
        self.assertIn("__ryzhukosAvvio", pagina)          # una volta per pagina
        self.assertIn("el.remove()", pagina)              # finita, sparisce davvero
        # la schermata non deve dipendere dal flusso di eventi: nessuna chiamata dentro connect()
        inizio = pagina.index("function connect()")
        self.assertNotIn("avvio", pagina[inizio:inizio + 6000])


class TestSchermataAvvioServita(ServerCase):

    def test_il_server_consegna_il_logo_come_immagine(self):
        with urllib.request.urlopen(
                f"http://127.0.0.1:{self.port}/vendor/brand/ryzhukos-avvio.svg", timeout=10) as r:
            self.assertEqual(r.status, 200)
            self.assertTrue(r.headers["Content-Type"].startswith("image/svg+xml"))
            self.assertIn(b"<svg", r.read(200))


if __name__ == "__main__":
    unittest.main()
