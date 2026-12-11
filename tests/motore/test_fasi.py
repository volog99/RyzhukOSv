"""MZ0a, criterio 1 (parte «fasi.json coerente con TRANSITIONS») e dati del
motore: soglie predefinite e principi fissi."""

import unittest

from ryzhuk_os.contracts.motore import Fase
from ryzhuk_os.motore.dati import carica_fasi, carica_principi, carica_ritorni, soglie_predefinite

from ryzhuk_os.contracts.work_order import WorkOrderStatus
from ryzhuk_os.durable import NORMATIVE_ORDER, can_transition

STATI = {status.value for status in WorkOrderStatus}


class FasiTest(unittest.TestCase):
    def test_fasi_coerenti_con_transizioni(self):
        fasi = carica_fasi()
        self.assertTrue(all(isinstance(fase, Fase) for fase in fasi))
        catena = [stato for fase in fasi for stato in fase.stati]
        for stato in catena:
            self.assertIn(stato, STATI)
        self.assertEqual(tuple(catena), NORMATIVE_ORDER)
        for prima, dopo in zip(catena, catena[1:]):
            with self.subTest(arco=prima + " -> " + dopo):
                self.assertTrue(can_transition(prima, dopo))

    def test_ogni_fase_ha_uscita_e_plugin(self):
        fasi = carica_fasi()
        self.assertEqual(len({fase.id for fase in fasi}), len(fasi))
        for fase in fasi:
            with self.subTest(fase=fase.id):
                self.assertTrue(fase.uscita)
                self.assertTrue(fase.plugin.startswith("fase."))

    def test_ritorni_ben_formati(self):
        soglie = soglie_predefinite()
        ritorni = carica_ritorni()
        self.assertTrue(ritorni)
        for ritorno in ritorni:
            with self.subTest(ritorno=ritorno):
                self.assertEqual(
                    set(ritorno), {"nome", "da", "a", "ripresa", "condizione", "tetto"}
                )
                for chiave in ("da", "a", "ripresa"):
                    self.assertIn(ritorno[chiave], STATI)
                self.assertTrue(ritorno["condizione"])
                if ritorno["tetto"] is not None:
                    self.assertIn(ritorno["tetto"], soglie)

    def test_ritorni_della_spec(self):
        ritorni = carica_ritorni()
        domande = {r["da"]: r for r in ritorni if r["nome"] == "domanda"}
        attesi = {
            "draft",
            "clarified",
            "scoped",
            "risk_assessed",
            "planned",
            "running",
            "independent_review",
        }
        self.assertEqual(set(domande), attesi)
        for da, ritorno in domande.items():
            self.assertEqual(ritorno["a"], "waiting_input")
            self.assertEqual(ritorno["ripresa"], da)
        revisione = [r for r in ritorni if r["nome"] == "revisione_con_difetti"]
        self.assertEqual(len(revisione), 1)
        self.assertEqual((revisione[0]["da"], revisione[0]["a"]), ("independent_review", "running"))
        self.assertEqual(revisione[0]["tetto"], "motore.giri_revisione_max")


class SoglieTest(unittest.TestCase):
    def test_soglie_della_spec(self):
        soglie = soglie_predefinite()
        attese = {
            "motore.ora_decisione_minuti": 60,
            "motore.giri_critica_max": 3,
            "motore.giri_revisione_max": 2,
            "motore.rossi_uguali_max": 2,
            "motore.giri_senza_progresso_max": 2,
            "motore.minuti_senza_progresso": 30,
            "motore.tetto_tappa_eur": 1,
            "motore.previsione_alta": 0.8,
            "motore.previsione_min_n": 10,
            "motore.previsione_min_basso": 0.7,
        }
        for chiave, valore in attese.items():
            self.assertEqual(soglie[chiave], valore)
        self.assertIn("motore.turni_max_tappa", soglie)
        for chiave, valore in soglie.items():
            with self.subTest(chiave=chiave):
                self.assertTrue(chiave.startswith("motore."))
                self.assertIsInstance(valore, (int, float))
                self.assertNotIsInstance(valore, bool)
                self.assertGreater(valore, 0)

    def test_soglie_restituite_in_copia(self):
        soglie_predefinite()["motore.giri_critica_max"] = 99
        self.assertEqual(soglie_predefinite()["motore.giri_critica_max"], 3)


class PrincipiTest(unittest.TestCase):
    def test_principi_fissi(self):
        principi = carica_principi()
        self.assertGreaterEqual(len(principi), 5)
        self.assertEqual(len({p["id"] for p in principi}), len(principi))
        for principio in principi:
            with self.subTest(principio=principio.get("id")):
                self.assertEqual(set(principio), {"id", "testo", "fonte"})
                self.assertTrue(principio["testo"].strip())
                self.assertTrue(principio["fonte"].strip())


if __name__ == "__main__":
    unittest.main()
