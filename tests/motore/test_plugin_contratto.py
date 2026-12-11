"""MZ0a, criterio 3: dichiarazione ed esito validi contro lo schema, nessun
import dei moduli autorevoli; un plugin che usa `ctx.store` o `set_flag` fallisce."""

import importlib
import json
import unittest
from pathlib import Path
from unittest import mock

import jsonschema

from ryzhuk_os import feature_flags
from ryzhuk_os.motore import registro as registro_mod
from ryzhuk_os.motore.controllo import problemi_plugin, problemi_sorgente
from ryzhuk_os.motore.protocollo import PORTE, Contesto, PortaNonDisponibile
from ryzhuk_os.motore.registro import FLAG_NUCLEO, PluginRifiutato, Registro
from tests.fakes.motore_plugin_buono import FLAG, PluginBuono
from tests.fakes.motore_plugin_set_flag import PluginSetFlag
from tests.fakes.motore_plugin_store import PluginStore

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas" / "contracts"


def validator(nome):
    schema = json.loads((SCHEMAS / nome).read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema)


def carica(voce):
    modulo, classe = voce[0].split(":")
    return getattr(importlib.import_module(modulo), classe)()


class PluginDelRegistroTest(unittest.TestCase):
    def test_ogni_plugin_predefinito_rispetta_il_contratto(self):
        dichiarazioni = validator("motore-dichiarazione.schema.json")
        for voce in registro_mod.PREDEFINITI:
            with self.subTest(plugin=voce[0]):
                plugin = carica(voce)
                self.assertEqual(problemi_plugin(plugin), [])
                dichiarazioni.validate(plugin.dichiara().to_dict())

    def test_plugin_finto_pulito_rispetta_il_contratto(self):
        plugin = PluginBuono()
        self.assertEqual(problemi_plugin(plugin), [])
        validator("motore-dichiarazione.schema.json").validate(plugin.dichiara().to_dict())
        esito = plugin.esegui(Contesto(leggi_soglia=lambda c: 2, ledger=lambda e, **d: None))
        validator("motore-esito.schema.json").validate(esito.to_dict())


class PluginCheEscono(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(feature_flags.DEFAULTS, {FLAG: False})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.registro = Registro(lambda nome: nome in {FLAG_NUCLEO, FLAG})

    def test_plugin_che_usa_ctx_store_fallisce(self):
        problemi = problemi_plugin(PluginStore())
        self.assertTrue(any("store" in p for p in problemi), problemi)
        with self.assertRaises(PluginRifiutato):
            self.registro.register(PluginStore(), FLAG)

    def test_plugin_che_usa_set_flag_fallisce(self):
        problemi = problemi_plugin(PluginSetFlag())
        self.assertTrue(any("feature_flags" in p for p in problemi), problemi)
        with self.assertRaises(PluginRifiutato):
            self.registro.register(PluginSetFlag(), FLAG)

    def test_a_runtime_il_contesto_non_ha_lo_store(self):
        ctx = Contesto()
        for nome in ("store", "set_flag", "setting", "set_setting", "credentials"):
            with self.subTest(nome=nome), self.assertRaises(AttributeError):
                getattr(ctx, nome)
        with self.assertRaises(AttributeError):
            ctx.store = object()


class ContestoTest(unittest.TestCase):
    def test_porte_sconosciute_rifiutate(self):
        with self.assertRaises(ValueError):
            Contesto(store=object())

    def test_porta_mancante(self):
        with self.assertRaises(PortaNonDisponibile):
            Contesto().leggi_soglia("motore.giri_revisione_max")

    def test_soglie_solo_del_motore(self):
        ctx = Contesto(leggi_soglia=lambda chiave: 10)
        self.assertEqual(ctx.leggi_soglia("motore.giri_revisione_max"), 10)
        for chiave in ("governor.monthly_cap_eur", "flag.motore_progetto", ""):
            with self.subTest(chiave=chiave), self.assertRaises(ValueError):
                ctx.leggi_soglia(chiave)

    def test_ledger_solo_scrittura(self):
        ctx = Contesto(ledger=lambda evento, **dettagli: "riga-segreta")
        self.assertIsNone(ctx.ledger("x", a=1))

    def test_segreto_e_un_riferimento(self):
        ctx = Contesto(chiedi_segreto=lambda nome: "rif:" + nome)
        self.assertEqual(ctx.chiedi_segreto("github"), "rif:github")
        with self.assertRaises(ValueError):
            ctx.chiedi_segreto("")

    def test_porte_non_sostituibili_da_un_alias(self):
        ctx = Contesto(gate=lambda azione, **d: "ok")
        alias = ctx
        with self.assertRaises(TypeError):
            alias._porte["gate"] = lambda azione, **d: "aggirato"
        self.assertEqual(ctx.gate("x"), "ok")

    def test_controlli_anche_dentro_la_porta(self):
        ctx = Contesto(
            leggi_soglia=lambda chiave: 1,
            scrivi_esito=lambda esito: None,
            chiedi_segreto=lambda nome: "rif",
        )
        porte = ctx._porte
        with self.assertRaises(ValueError):
            porte["leggi_soglia"]("governor.monthly_cap_eur")
        with self.assertRaises(ValueError):
            porte["scrivi_esito"]("non un esito")
        with self.assertRaises(ValueError):
            porte["chiedi_segreto"]("")

    def test_ogni_porta_e_un_metodo(self):
        for porta in PORTE:
            with self.subTest(porta=porta):
                self.assertTrue(callable(getattr(Contesto, porta)))


class ScansioneSorgenteTest(unittest.TestCase):
    VIETATI = {
        "permissions": "import ryzhuk_os.permissions\n",
        "gate": "from ryzhuk_os import gate\n",
        "store": "from ...store import Store\n",
        "ledger": "from ryzhuk_os.ledger import Ledger\n",
        "vault": "import ryzhuk_os.vault as v\n",
        "subprocess": "import subprocess\n",
        "importlib": "import importlib\n",
        "getattr ctx": "def esegui(self, ctx):\n    return getattr(ctx, 'store')\n",
        "porta ignota": "def esegui(self, ctx):\n    return ctx._porte\n",
        "__import__": "x = __import__('os')\n",
        "set_setting": "def f(s):\n    s.set_setting('a', 1)\n",
        # Revisione PR #68: si ammettono solo moduli in elenco, non si vietano a uno a uno.
        "sys.modules": "import sys\nos = sys.modules['os']\n",
        "builtins": "import builtins\nbuiltins.__import__('os')\n",
        "os con alias": "import os as o\no.system('x')\n",
        "import con asterisco": "from json import *\n",
        "asyncio": "import asyncio\n",
        "ssl": "import ssl\n",
        "ftplib": "from ftplib import FTP\n",
        "smtplib": "import smtplib\n",
        "terze parti": "import yaml\n",
        "__builtins__": "f = __builtins__['open']\n",
        "attributo dunder": "x = ().__class__.__base__.__subclasses__()\n",
        "alias del contesto": "def esegui(self, ctx):\n    c = ctx\n    return c._porte\n",
        "getattr su alias": "def f(c):\n    return getattr(c, '_porte')\n",
        # Ricontrollo di 4bad765: per ogni modulo solo i nomi in elenco, niente accesso per stringa.
        "typing.sys": "import typing\ntyping.sys.modules['os'].system('x')\n",
        "dataclasses.inspect": "from dataclasses import inspect\n",
        "enum.sys": "import enum\nx = enum.sys\n",
        "modulo come valore": "import typing\nt = typing\nt.sys\n",
        "attrgetter": "from operator import attrgetter\n",
        "operator": "import operator\n",
        "format con campi": "def f(ctx):\n    return '{0._porte}'.format(ctx)\n",
        "format_map": "def f(d):\n    return '{a.__class__}'.format_map(d)\n",
        "string.Formatter": "from string import Formatter\n",
        "open": "open('x', 'w')\n",
        "input": "input()\n",
        "breakpoint": "breakpoint()\n",
        "nome non dei contratti": "from ryzhuk_os.contracts.motore import json\n",
        "nome non del protocollo": "from ryzhuk_os.motore.protocollo import _porta_controllata\n",
    }
    AMMESSI = (
        "from ryzhuk_os.contracts.motore import Esito\n",
        "from ryzhuk_os.motore.protocollo import Contesto\n",
        "from ..protocollo import Contesto\n",
        "import json\nimport re\n",
        "def esegui(self, ctx):\n    return ctx.egress('testo', 'github')\n",
        "from __future__ import annotations\nimport math\nfrom collections import Counter\n",
        "class P:\n    def __init__(self):\n        super().__init__()\n        self._n = 0\n\n"
        "    def _aiuto(self):\n        return self._n\n",
        "import collections.abc\nx = collections.abc.Mapping\n",
        "import json\njson.dumps({})\n",
        "from ryzhuk_os.contracts import motore\nx = motore.Esito\n",
        "import re\nre.compile('a')\n",
        "from dataclasses import dataclass, field\nfrom typing import Any\n",
        "import ryzhuk_os.contracts.motore\nx = ryzhuk_os.contracts.motore.Esito\n",
    )

    def test_vietati(self):
        for nome, sorgente in self.VIETATI.items():
            with self.subTest(caso=nome):
                self.assertNotEqual(problemi_sorgente(sorgente), [])

    def test_ammessi(self):
        for sorgente in self.AMMESSI:
            with self.subTest(sorgente=sorgente):
                self.assertEqual(problemi_sorgente(sorgente), [])

    def test_sorgente_vuoto_o_rotto(self):
        self.assertEqual(problemi_sorgente(""), [])
        self.assertNotEqual(problemi_sorgente("def ("), [])


if __name__ == "__main__":
    unittest.main()
