"""MZ0a, criterio 6 («Come si aggiunge una funzione», spec 2.6): un plugin
nuovo si aggiunge con un file nuovo, una riga nel registro e una nel flag, e
gira; il diff fuori da quei percorsi e' segnalato."""

import sys
import tempfile
import textwrap
import types
import unittest
from pathlib import Path
from unittest import mock

from ryzhuk_os import feature_flags
from ryzhuk_os.motore import registro as registro_mod
from ryzhuk_os.motore.controllo import fuori_perimetro_aggiunta, problemi_sorgente
from ryzhuk_os.motore.protocollo import Contesto

NOME = "file_grandi"
MODULO = "motore_plugin_file_grandi_finto"
PLUGIN = textwrap.dedent(
    '''
    """Controllo finto prima dell'unione: nessun file sopra 1 MB."""

    from ryzhuk_os.contracts.motore import Dichiarazione, Esito
    from ryzhuk_os.motore.protocollo import Contesto


    class PluginFileGrandi:
        nome = "controllo.file_grandi"
        versione_contratto = 1
        ruolo = "controllo"

        def dichiara(self) -> Dichiarazione:
            return Dichiarazione(nome=self.nome, ruolo=self.ruolo, flag="motore_file_grandi")

        def esegui(self, ctx: Contesto) -> Esito:
            ctx.ledger("controllo.file_grandi", esito="nessun file grande")
            return Esito(stato="fatto", uscite={"file_grandi": 0})
    '''
)


def aggiungi_riga(sorgente: str, ancora: str, riga: str) -> str:
    """Inserisce `riga` subito dopo la prima riga che comincia con `ancora`."""
    righe = sorgente.splitlines(keepends=True)
    indice = next(i for i, testo in enumerate(righe) if testo.startswith(ancora))
    righe.insert(indice + 1, riga + "\n")
    return "".join(righe)


def esegui_sorgente(nome: str, sorgente: str, percorso: str, pacchetto: str) -> types.ModuleType:
    modulo = types.ModuleType(nome)
    modulo.__package__ = pacchetto
    modulo.__file__ = percorso
    # `dataclasses` cerca il modulo in `sys.modules`: lo si registra solo per il tempo dell'esecuzione.
    with mock.patch.dict(sys.modules, {nome: modulo}):
        exec(compile(sorgente, percorso, "exec"), modulo.__dict__)
    return modulo


class AggiuntaPluginTest(unittest.TestCase):
    def test_aggiunta_plugin_senza_toccare_il_nucleo(self):
        self.addCleanup(sys.modules.pop, MODULO, None)
        with tempfile.TemporaryDirectory() as cartella:
            Path(cartella, MODULO + ".py").write_text(PLUGIN, encoding="utf-8")
            self.assertEqual(problemi_sorgente(PLUGIN), [])

            # 1 riga nel flag: `DEFAULTS` accetta la voce nuova cosi' com'e'.
            flag_src = Path(feature_flags.__file__).read_text(encoding="utf-8")
            flag_nuovo = aggiungi_riga(flag_src, "DEFAULTS:", '    "motore_file_grandi": False,')
            defaults = esegui_sorgente(
                "ff_finto", flag_nuovo, feature_flags.__file__, "ryzhuk_os"
            ).DEFAULTS
            self.assertEqual(set(defaults) - set(feature_flags.DEFAULTS), {"motore_file_grandi"})

            # 1 riga nel registro: `PREDEFINITI` accetta la voce nuova cosi' com'e'.
            reg_src = Path(registro_mod.__file__).read_text(encoding="utf-8")
            voce = f'    ("{MODULO}:PluginFileGrandi", "motore_file_grandi", ()),'
            reg_nuovo = aggiungi_riga(reg_src, "PREDEFINITI:", voce)
            registro_nuovo = esegui_sorgente(
                "reg_finto", reg_nuovo, registro_mod.__file__, "ryzhuk_os.motore"
            )
            self.assertEqual(len(registro_nuovo.PREDEFINITI), len(registro_mod.PREDEFINITI) + 1)

            scritture = []
            ctx = Contesto(ledger=lambda evento, **dettagli: scritture.append(evento))
            with (
                mock.patch.dict(feature_flags.DEFAULTS, defaults),
                mock.patch.object(sys, "path", [cartella, *sys.path]),
            ):
                registro = registro_nuovo.da_predefiniti(lambda nome: True)
                esito = registro.esegui("controllo.file_grandi", ctx)

        self.assertEqual(esito.stato.value, "fatto")
        self.assertEqual(esito.uscite, {"file_grandi": 0})
        self.assertEqual(scritture, ["controllo.file_grandi"])

        diff = [
            f"ryzhuk_os/motore/plugin/{NOME}.py",
            "ryzhuk_os/motore/registro.py",
            "ryzhuk_os/feature_flags.py",
            "schemas/motore/soglie.default.json",
            f"tests/motore/test_{NOME}.py",
        ]
        self.assertEqual(fuori_perimetro_aggiunta(diff, NOME), [])


class PerimetroTest(unittest.TestCase):
    def test_nucleo_o_altro_plugin_fuori_perimetro(self):
        diff = [
            f"ryzhuk_os/motore/plugin/{NOME}.py",
            "ryzhuk_os/durable.py",
            "ryzhuk_os/motore/plugin/altro.py",
            "ryzhuk_os/motore/protocollo.py",
        ]
        self.assertEqual(
            fuori_perimetro_aggiunta(diff, NOME),
            [
                "ryzhuk_os/durable.py",
                "ryzhuk_os/motore/plugin/altro.py",
                "ryzhuk_os/motore/protocollo.py",
            ],
        )

    def test_contratto_solo_se_dichiarato(self):
        diff = [
            "ryzhuk_os/contracts/motore.py",
            "schemas/contracts/motore-tappa.schema.json",
            ".cline/memory/contract-registry.md",
        ]
        self.assertEqual(fuori_perimetro_aggiunta(diff, NOME), diff)
        self.assertEqual(fuori_perimetro_aggiunta(diff, NOME, cambia_contratto=True), [])

    def test_percorsi_windows_e_vuoti(self):
        self.assertEqual(
            fuori_perimetro_aggiunta(["ryzhuk_os\\feature_flags.py", "", "  "], NOME), []
        )
        self.assertEqual(fuori_perimetro_aggiunta([], NOME), [])

    def test_nome_non_valido(self):
        for nome in ("", "../x", "a/b", "A B"):
            with self.subTest(nome=nome), self.assertRaises(ValueError):
                fuori_perimetro_aggiunta([], nome)


if __name__ == "__main__":
    unittest.main()
