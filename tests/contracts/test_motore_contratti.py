"""MZ0a, criterio 4: i tipi di `contracts/motore.py` fanno andata e ritorno,
rifiutano i campi non validi e ignorano in lettura i campi sconosciuti."""

import json
import unittest
from pathlib import Path

import jsonschema

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.motore import (
    SCHEMA_VERSION,
    CategoriaDomanda,
    ControlloCI,
    DecisioneAutomatica,
    Dichiarazione,
    Difetto,
    Domanda,
    Esito,
    EsitoCI,
    Fase,
    Piano,
    Preferenza,
    PropostaMiglioramento,
    Revisione,
    StatoPR,
    Tappa,
    sola_lettura,
)

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas" / "contracts"


def tappa(id="T1", dipendenze=()):
    return Tappa(
        id=id,
        titolo="Contratti",
        dipendenze=dipendenze,
        file_toccati=("ryzhuk_os/contracts/motore.py",),
        stato="running",
        branch="tappa/t1",
        pr=12,
        spec="docs/spec.md",
        modello="sonnet",
    )


def esempi():
    """Un esempio pieno per ogni tipo registrato."""
    return [
        Fase(
            id="spec",
            nome="Spec",
            stati=("risk_assessed",),
            uscita="spec con ok",
            plugin="fase.spec",
        ),
        tappa(),
        Piano(
            id="P1",
            titolo="Piano finto",
            spec="docs/spec.md",
            tappe=(tappa("T1"), tappa("T2", ("T1",))),
            risorse_esterne=("gh autenticato",),
            dipendenze_nuove=("pacchetto-finto",),
        ),
        Domanda(
            id="D1",
            testo="Quale colore?",
            tipo="preferenza",
            categoria="preferenza",
            opzioni=("scuro", "chiaro"),
            consigliata="scuro",
            perche="stile hi-tech",
            creata_il="2026-12-11T10:00:00Z",
            scade_il="2026-12-11T11:00:00Z",
            decisione_automatica="scuro",
        ),
        Preferenza(
            chiave="tema",
            scelta="scuro",
            perche="contrasto",
            fonte="quaderno.md",
            valido_da="2026-12-10",
            valido_fino="2026-12-11",
            sostituita_da="tema-2",
        ),
        DecisioneAutomatica(
            id="A1",
            domanda_id="D1",
            scelta="scuro",
            origine="scadenza",
            deciso_il="2026-12-11T11:00:00Z",
            stato="cambiata",
            nuova_scelta="chiaro",
        ),
        StatoPR(
            numero=7,
            branch="tappa/t1",
            titolo="Tappa T1",
            stato="aperta",
            bozza=True,
            head_sha="abc1234",
        ),
        EsitoCI(
            pr=7,
            head_sha="abc1234",
            controlli=(
                ControlloCI(
                    nome="quality (3.10)", evento="push", stato="completed", conclusione="success"
                ),
                ControlloCI(nome="quality (3.10)", evento="pull_request", stato="in_progress"),
            ),
            letto_il="2026-12-11T12:00:00Z",
        ),
        Revisione(
            id="R1",
            oggetto="PR #7",
            revisore="revisore-pr",
            giro=2,
            difetti=(
                Difetto(
                    gravita="alta",
                    descrizione="manca il permesso",
                    file="a.py",
                    riga=3,
                    scenario="x",
                ),
                Difetto(gravita="bassa", descrizione="nome poco chiaro"),
            ),
        ),
        PropostaMiglioramento(
            id="M1",
            errore="rosso ripetuto",
            regola="stop dopo due rossi",
            controllo="test_ciclo_correzione_stop",
            origine="retrospettiva",
            stato="applicata",
        ),
        Dichiarazione(
            nome="controllo.finto",
            ruolo="controllo",
            flag="motore_progetto",
            ingressi=("diff",),
            uscite=("esito",),
            permessi=("lettura",),
            soglie=("motore.giri_revisione_max",),
        ),
        Esito(stato="fatto", messaggio="ok", uscite={"righe": 3, "nota": "pulito"}),
    ]


def schema_for(contract):
    name = type(contract).CONTRACT_TYPE + ".schema.json"
    schema = json.loads((SCHEMAS / name).read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema)


class RoundTripTest(unittest.TestCase):
    def test_ogni_tipo_fa_andata_e_ritorno(self):
        for contract in esempi():
            with self.subTest(tipo=type(contract).__name__):
                self.assertEqual(type(contract).from_dict(contract.to_dict()), contract)
                self.assertEqual(decode_contract(encode_contract(contract)), contract)

    def test_ogni_tipo_ha_schema_version_intero(self):
        self.assertEqual(SCHEMA_VERSION, 1)
        for contract in esempi():
            with self.subTest(tipo=type(contract).__name__):
                self.assertIs(type(contract.schema_version), int)
                self.assertEqual(contract.to_dict()["schemaVersion"], 1)
                self.assertTrue(type(contract).CONTRACT_TYPE.startswith("motore-"))

    def test_ogni_tipo_rispetta_il_suo_schema(self):
        for contract in esempi():
            with self.subTest(tipo=type(contract).__name__):
                schema_for(contract).validate(contract.to_dict())

    def test_campo_sconosciuto_ignorato_in_lettura(self):
        for contract in esempi():
            with self.subTest(tipo=type(contract).__name__):
                data = dict(contract.to_dict(), campoDelFuturo="x")
                self.assertEqual(type(contract).from_dict(data), contract)

    def test_dato_piu_nuovo_si_apre_in_sola_lettura(self):
        fase = esempi()[0]
        self.assertFalse(sola_lettura(fase))
        nuova = Fase.from_dict(dict(fase.to_dict(), schemaVersion=2))
        self.assertTrue(sola_lettura(nuova))

    def test_valori_vuoti_danno_un_errore_di_contratto(self):
        for contract in esempi():
            with self.subTest(tipo=type(contract).__name__):
                cls = type(contract)
                if cls is Esito:
                    continue  # un esito vuoto e' valido: stato «fatto»
                with self.assertRaises(ContractValidationError):
                    cls.from_dict({})

    def test_esito_vuoto_vale_fatto(self):
        self.assertEqual(Esito.from_dict({}).stato.value, "fatto")


class CampiNonValidiTest(unittest.TestCase):
    def test_fase_rifiuta_stato_sconosciuto_e_lista_vuota(self):
        with self.assertRaises(ContractValidationError):
            Fase(id="x", nome="x", stati=("inventato",), uscita="x")
        with self.assertRaises(ContractValidationError):
            Fase(id="x", nome="x", stati=(), uscita="x")

    def test_tappa_rifiuta_pr_negativa_e_dipendenza_da_se(self):
        with self.assertRaises(ContractValidationError):
            Tappa(id="T1", titolo="x", pr=-1)
        with self.assertRaises(ContractValidationError):
            Tappa(id="T1", titolo="x", dipendenze=("T1",))
        with self.assertRaises(ContractValidationError):
            Tappa(id="T1", titolo="x", stato="inventato")

    def test_piano_rifiuta_tappe_doppie_e_dipendenze_ignote(self):
        with self.assertRaises(ContractValidationError):
            Piano(id="P", titolo="x", spec="s", tappe=(tappa("T1"), tappa("T1")))
        with self.assertRaises(ContractValidationError):
            Piano(id="P", titolo="x", spec="s", tappe=(tappa("T2", ("T9",)),))

    def test_domanda_consigliata_fuori_dalle_opzioni(self):
        with self.assertRaises(ContractValidationError):
            Domanda(
                id="D",
                testo="?",
                tipo="preferenza",
                categoria="preferenza",
                opzioni=("a",),
                consigliata="b",
            )

    def test_domanda_che_non_scade_non_ha_decisione_automatica(self):
        for categoria in CategoriaDomanda:
            if categoria.value in ("preferenza", "informazione"):
                continue
            with self.subTest(categoria=categoria.value):
                domanda = Domanda(id="D", testo="?", tipo="preferenza", categoria=categoria.value)
                self.assertFalse(domanda.scade)
                with self.assertRaises(ContractValidationError):
                    Domanda(
                        id="D",
                        testo="?",
                        tipo="preferenza",
                        categoria=categoria.value,
                        opzioni=("a",),
                        consigliata="a",
                        decisione_automatica="a",
                    )

    def test_domanda_tipo_sconosciuto(self):
        with self.assertRaises(ContractValidationError):
            Domanda(id="D", testo="?", tipo="boh", categoria="preferenza")

    def test_preferenza_valido_fino_prima_di_valido_da(self):
        with self.assertRaises(ContractValidationError):
            Preferenza(
                chiave="k",
                scelta="s",
                perche="p",
                fonte="f",
                valido_da="2026-12-11",
                valido_fino="2026-12-10",
            )

    def test_decisione_cambiata_senza_nuova_scelta(self):
        with self.assertRaises(ContractValidationError):
            DecisioneAutomatica(
                id="A",
                domanda_id="D",
                scelta="a",
                origine="scadenza",
                deciso_il="t",
                stato="cambiata",
            )
        self.assertEqual(DecisioneAutomatica.ETICHETTA, "deciso, da confermare")

    def test_stato_pr_e_ci_rifiutano_numeri_non_validi(self):
        with self.assertRaises(ContractValidationError):
            StatoPR(numero=0, branch="b", titolo="t")
        with self.assertRaises(ContractValidationError):
            EsitoCI(pr=1, head_sha="", controlli=())
        with self.assertRaises(ContractValidationError):
            ControlloCI(nome="q", evento="push", stato="completed", conclusione="")
        with self.assertRaises(ContractValidationError):
            ControlloCI(nome="q", evento="push", stato="queued", conclusione="success")
        with self.assertRaises(ContractValidationError):
            ControlloCI(nome="q", evento="cron", stato="queued")

    def test_revisione_giro_e_gravita(self):
        with self.assertRaises(ContractValidationError):
            Revisione(id="R", oggetto="o", revisore="r", giro=0)
        with self.assertRaises(ContractValidationError):
            Difetto(gravita="enorme", descrizione="x")
        revisione = esempi()[8]
        self.assertTrue(revisione.ha_difetti_alti)

    def test_proposta_applicata_senza_controllo(self):
        with self.assertRaises(ContractValidationError):
            PropostaMiglioramento(id="M", errore="e", regola="r", stato="applicata")

    def test_dichiarazione_ruolo_e_soglie(self):
        with self.assertRaises(ContractValidationError):
            Dichiarazione(nome="n", ruolo="boh", flag="f")
        with self.assertRaises(ContractValidationError):
            Dichiarazione(nome="n", ruolo="fase", flag="f", soglie=("governor.monthly_cap_eur",))

    def test_esito_fallito_senza_messaggio_e_uscite_non_json(self):
        with self.assertRaises(ContractValidationError):
            Esito(stato="fallito")
        with self.assertRaises(ContractValidationError):
            Esito(uscite={"": 1})
        with self.assertRaises(ContractValidationError):
            Esito(uscite={"x": object()})

    def test_schema_version_non_intero_rifiutato(self):
        data = dict(esempi()[0].to_dict(), schemaVersion="uno")
        with self.assertRaises(ContractValidationError):
            Fase.from_dict(data)


if __name__ == "__main__":
    unittest.main()
