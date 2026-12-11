"""MZ0b, criterio 5 (LOW ereditato da MZ0a): un contratto motore-* piu' nuovo si legge in sola lettura."""

import unittest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.codec import UnknownContractType, UnsupportedSchemaVersion
from ryzhuk_os.contracts.motore import REGISTRATI, Fase, sola_lettura


def busta(versione):
    fase = Fase(id="spec", nome="Spec", stati=("risk_assessed",), uscita="spec con ok")
    dati = encode_contract(fase)
    dati["schemaVersion"] = versione
    dati["data"] = dict(dati["data"], schemaVersion=versione, campoFuturo="ignorato")
    return dati


class VersioneNuovaTest(unittest.TestCase):
    def test_versione_piu_nuova_si_legge_in_sola_lettura(self):
        letto = decode_contract(busta("2"))
        self.assertIsInstance(letto, Fase)
        self.assertEqual(letto.schema_version, 2)
        self.assertTrue(sola_lettura(letto))
        with self.assertRaises(UnknownContractType):
            encode_contract(letto)

    def test_busta_e_dati_discordi_vale_la_busta(self):
        dati = busta("3")
        dati["data"]["schemaVersion"] = 1
        letto = decode_contract(dati)
        self.assertEqual(letto.schema_version, 3)
        self.assertTrue(sola_lettura(letto))

    def test_ogni_tipo_motore_accetta_il_piu_nuovo_e_rifiuta_il_piu_vecchio(self):
        for tipo in REGISTRATI:
            with self.subTest(tipo=tipo.CONTRACT_TYPE):
                with self.assertRaises(UnsupportedSchemaVersion):
                    decode_contract(
                        {"contractType": tipo.CONTRACT_TYPE, "schemaVersion": "0", "data": {}}
                    )
                # Con la versione piu' nuova si arriva alla classe: i dati vuoti danno un
                # errore di contratto, oppure (tipi con tutti i campi facoltativi) un
                # oggetto con la versione della busta.
                try:
                    letto = decode_contract(
                        {"contractType": tipo.CONTRACT_TYPE, "schemaVersion": "9", "data": {}}
                    )
                except UnsupportedSchemaVersion:
                    self.fail("versione piu' nuova rifiutata")
                except Exception:  # noqa: BLE001 - qualunque errore di contratto va bene
                    continue
                self.assertEqual(letto.schema_version, 9)

    def test_versioni_non_valide_restano_rifiutate(self):
        for versione in ("0", "uno", "", "1.5", "-2"):
            with self.subTest(versione=versione):
                with self.assertRaises(UnsupportedSchemaVersion):
                    decode_contract(busta(versione))

    def test_contratti_non_motore_restano_rigidi(self):
        with self.assertRaises(UnsupportedSchemaVersion):
            decode_contract({"contractType": "work-order", "schemaVersion": "2.0", "data": {}})
        with self.assertRaises(UnsupportedSchemaVersion):
            decode_contract({"contractType": "work-order", "schemaVersion": "2", "data": {}})


if __name__ == "__main__":
    unittest.main()
