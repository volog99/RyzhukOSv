"""MZ0a, criterio 2: un plugin si registra, gira solo col flag acceso, e un
plugin che parla un contratto piu' nuovo del nucleo e' rifiutato."""

import unittest
from unittest import mock

from ryzhuk_os import feature_flags
from ryzhuk_os.contracts.motore import Esito
from ryzhuk_os.motore import registro as registro_mod
from ryzhuk_os.motore.protocollo import Contesto
from ryzhuk_os.motore.registro import (
    FLAG_NUCLEO,
    VERSIONE_CONTRATTO,
    PluginRifiutato,
    Registro,
    da_predefiniti,
)
from tests.fakes.motore_plugin_buono import (
    FLAG,
    PluginBuono,
    PluginCheSiRompe,
    PluginDipendente,
    PluginFuturo,
    PluginSenzaEsito,
    PluginSpia,
)

FLAG_FINTI = {FLAG: False, "motore_controllo_dipendente": False}


def contesto(scritture=None):
    scritture = [] if scritture is None else scritture
    return Contesto(
        leggi_soglia=lambda chiave: 2,
        ledger=lambda evento, **dettagli: scritture.append((evento, dettagli)),
    )


class RegistroTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(feature_flags.DEFAULTS, FLAG_FINTI)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.accesi = {FLAG_NUCLEO, FLAG, "motore_controllo_dipendente"}
        self.registro = Registro(lambda nome: nome in self.accesi)

    def test_registro_flag_e_versione(self):
        plugin = PluginBuono()
        self.registro.register(plugin, FLAG)
        self.assertEqual(self.registro.nomi(), ("controllo.finto",))

        scritture = []
        esito = self.registro.esegui("controllo.finto", contesto(scritture))
        self.assertEqual(esito.stato.value, "fatto")
        self.assertEqual(esito.uscite, {"soglia": 2})
        self.assertEqual(scritture, [("controllo.finto", {"soglia": 2})])

        self.accesi.discard(FLAG)
        esito = self.registro.esegui("controllo.finto", contesto())
        self.assertEqual(esito.stato.value, "saltato")
        self.assertEqual(plugin.chiamate, 1)

        with self.assertRaises(PluginRifiutato):
            self.registro.register(PluginFuturo(), FLAG)
        self.assertNotIn("controllo.futuro", self.registro.nomi())

    def test_nucleo_spento_non_esegue_nulla(self):
        plugin = PluginBuono()
        self.registro.register(plugin, FLAG)
        self.accesi.discard(FLAG_NUCLEO)
        self.assertEqual(self.registro.esegui("controllo.finto", contesto()).stato.value, "saltato")
        self.assertEqual(plugin.chiamate, 0)

    def test_flag_motore_progetto_spento_di_base(self):
        self.assertIn(FLAG_NUCLEO, feature_flags.DEFAULTS)
        self.assertFalse(feature_flags.DEFAULTS[FLAG_NUCLEO])

    def test_versione_minore_accettata_con_avviso(self):
        with mock.patch.object(registro_mod, "VERSIONE_CONTRATTO", VERSIONE_CONTRATTO + 1):
            registro = Registro(lambda nome: True)
            with self.assertLogs("ryzhuk_os.motore.registro", level="WARNING"):
                registro.register(PluginBuono(), FLAG)
        self.assertEqual(registro.nomi(), ("controllo.finto",))

    def test_versione_non_valida_rifiutata(self):
        for versione in (0, -1, "1", None, True):
            with self.subTest(versione=versione):
                plugin = PluginBuono()
                plugin.versione_contratto = versione
                with self.assertRaises(PluginRifiutato):
                    Registro(lambda nome: True).register(plugin, FLAG)

    def test_flag_sconosciuto_o_incoerente_rifiutato(self):
        with self.assertRaises(PluginRifiutato):
            self.registro.register(PluginBuono(), "flag_inventato")
        with self.assertRaises(PluginRifiutato):
            self.registro.register(PluginBuono(), "motore_controllo_dipendente")
        with self.assertRaises(PluginRifiutato):
            self.registro.register(PluginBuono(), "")

    def test_plugin_senza_metodi_del_contratto_rifiutato(self):
        class SenzaMetodi:
            nome = "controllo.senza_metodi"
            versione_contratto = VERSIONE_CONTRATTO
            ruolo = "controllo"

        with self.assertRaises(PluginRifiutato):
            self.registro.register(SenzaMetodi(), FLAG)

    def test_nome_vuoto_o_doppio_rifiutato(self):
        self.registro.register(PluginBuono(), FLAG)
        with self.assertRaises(PluginRifiutato):
            self.registro.register(PluginBuono(), FLAG)
        vuoto = PluginBuono()
        vuoto.nome = ""
        with self.assertRaises(PluginRifiutato):
            self.registro.register(vuoto, FLAG)

    def test_dipendenze_dichiarate_prima(self):
        with self.assertRaises(PluginRifiutato):
            self.registro.register(
                PluginDipendente(), "motore_controllo_dipendente", ("controllo.finto",)
            )
        self.registro.register(PluginBuono(), FLAG)
        dipendente = PluginDipendente()
        self.registro.register(dipendente, "motore_controllo_dipendente", ("controllo.finto",))
        self.assertEqual(self.registro.nomi(), ("controllo.finto", "controllo.dipendente"))

        self.accesi.discard(FLAG)
        esito = self.registro.esegui("controllo.dipendente", contesto())
        self.assertEqual(esito.stato.value, "saltato")
        self.assertEqual(dipendente.chiamate, 0)

    def test_errore_di_un_plugin_resta_su_quel_plugin(self):
        self.registro.register(PluginCheSiRompe(), FLAG)
        self.registro.register(PluginBuono(), FLAG)
        with self.assertLogs("ryzhuk_os.motore.registro", level="ERROR"):
            esito = self.registro.esegui("controllo.rotto", contesto())
        self.assertEqual(esito.stato.value, "fallito")
        self.assertIn("controllo.rotto", esito.messaggio)
        self.assertNotIn("RuntimeError", esito.messaggio)
        self.assertEqual(self.registro.esegui("controllo.finto", contesto()).stato.value, "fatto")

    def test_esito_non_valido_diventa_fallito(self):
        self.registro.register(PluginSenzaEsito(), FLAG)
        esito = self.registro.esegui("controllo.senza_esito", contesto())
        self.assertIsInstance(esito, Esito)
        self.assertEqual(esito.stato.value, "fallito")

    def test_plugin_sconosciuto(self):
        with self.assertRaises(LookupError):
            self.registro.esegui("nessuno", contesto())

    def test_un_contesto_nuovo_per_esecuzione(self):
        spia = PluginSpia()
        ricevuti = spia.contesti
        self.registro.register(spia, FLAG)
        ctx = contesto()
        self.registro.esegui("controllo.finto", ctx)
        self.registro.esegui("controllo.finto", ctx)
        self.assertEqual(len(ricevuti), 2)
        self.assertIsNot(ricevuti[0], ctx)
        self.assertIsNot(ricevuti[0], ricevuti[1])

    def test_predefinito_rotto_non_ferma_gli_altri(self):
        voci = (
            ("tests.fakes.modulo_che_non_esiste:Plugin", FLAG, ()),
            ("tests.fakes.motore_plugin_store:PluginStore", FLAG, ()),
            ("tests.fakes.motore_plugin_buono:PluginBuono", FLAG, ()),
        )
        with (
            mock.patch.object(registro_mod, "PREDEFINITI", voci),
            self.assertLogs("ryzhuk_os.motore.registro", level="ERROR") as log,
        ):
            registro = da_predefiniti(lambda nome: nome in self.accesi)
        self.assertEqual(registro.nomi(), ("controllo.finto",))
        self.assertEqual(len(log.records), 2)

    def test_si_importa_solo_cio_che_sta_in_predefiniti(self):
        with self.assertRaises(registro_mod.PluginRifiutato):
            registro_mod._carica("tests.fakes.motore_plugin_buono:PluginBuono")

    def test_predefiniti(self):
        self.assertEqual(da_predefiniti(lambda nome: True).nomi(), ())
        voce = ("tests.fakes.motore_plugin_buono:PluginBuono", FLAG, ())
        with mock.patch.object(registro_mod, "PREDEFINITI", (voce,)):
            registro = da_predefiniti(lambda nome: nome in self.accesi)
        self.assertEqual(registro.nomi(), ("controllo.finto",))
        self.assertEqual(registro.esegui("controllo.finto", contesto()).stato.value, "fatto")


if __name__ == "__main__":
    unittest.main()
