"""MZ0a: confini del motore del progetto (spec 3.1 e 3.10).

- il contratto `motore` non entra in `contracts/__init__.py` e importa solo stdlib e codec/common/work_order;
- i moduli del motore importano da ryzhuk_os solo cio' che e' in lista;
- i plugin in `ryzhuk_os/motore/plugin/` passano la scansione del contratto;
- il contratto e' nel controllo del registro dei contratti.
"""

import ast
import sys
import unittest
from pathlib import Path

from ryzhuk_os.motore.controllo import problemi_sorgente

ROOT = Path(__file__).resolve().parents[1]
MOTORE = ROOT / "ryzhuk_os" / "motore"
CONTRATTO = ROOT / "ryzhuk_os" / "contracts" / "motore.py"
AMMESSI_DAL_MOTORE = (
    "ryzhuk_os.contracts.motore",
    "ryzhuk_os.contracts.common",
    "ryzhuk_os.contracts.work_order",
    "ryzhuk_os.durable",
    "ryzhuk_os.feature_flags",
    "ryzhuk_os.motore",
)
AMMESSI_DAL_CONTRATTO = ("codec", "common", "work_order")


def import_assoluti(percorso: Path, pacchetto: str) -> list[str]:
    """Moduli importati da `percorso`, con gli import relativi risolti."""
    albero = ast.parse(percorso.read_text(encoding="utf-8"))
    moduli = []
    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.Import):
            moduli.extend(alias.name for alias in nodo.names)
        elif isinstance(nodo, ast.ImportFrom):
            if nodo.level:
                base = pacchetto.split(".")[: len(pacchetto.split(".")) - nodo.level + 1]
                nome = ".".join(base + ([nodo.module] if nodo.module else []))
            else:
                nome = nodo.module or ""
            if nome == "ryzhuk_os":
                # `from ryzhuk_os import feature_flags` importa un modulo: conta il nome importato.
                moduli.extend(nome + "." + alias.name for alias in nodo.names)
            else:
                moduli.append(nome)
    return moduli


def pacchetto_di(percorso: Path) -> str:
    """Pacchetto da cui si risolvono gli import relativi (vale anche per `__init__.py`)."""
    return ".".join(percorso.relative_to(ROOT).parts[:-1])


class ArchitetturaMotoreTest(unittest.TestCase):
    def test_contratto_fuori_da_init(self):
        init = (ROOT / "ryzhuk_os" / "contracts" / "__init__.py").read_text(encoding="utf-8")
        self.assertNotIn("motore", init)

    def test_contratto_importa_solo_stdlib_e_base(self):
        for modulo in import_assoluti(CONTRATTO, "ryzhuk_os.contracts"):
            with self.subTest(modulo=modulo):
                if modulo.startswith("ryzhuk_os"):
                    self.assertIn(modulo.rsplit(".", 1)[-1], AMMESSI_DAL_CONTRATTO)
                    self.assertTrue(modulo.startswith("ryzhuk_os.contracts."))
                else:
                    radice = modulo.split(".")[0]
                    self.assertIn(radice, sys.stdlib_module_names | {"__future__"})

    def test_motore_importa_solo_la_lista(self):
        file = sorted(MOTORE.rglob("*.py"))
        self.assertTrue(file)
        for percorso in file:
            for modulo in import_assoluti(percorso, pacchetto_di(percorso)):
                if not modulo.startswith("ryzhuk_os"):
                    continue
                with self.subTest(file=percorso.name, modulo=modulo):
                    self.assertTrue(
                        any(modulo == a or modulo.startswith(a + ".") for a in AMMESSI_DAL_MOTORE),
                        modulo,
                    )

    def test_plugin_del_motore_passano_la_scansione(self):
        cartella = MOTORE / "plugin"
        for percorso in sorted(cartella.glob("*.py")) if cartella.is_dir() else []:
            with self.subTest(plugin=percorso.name):
                self.assertEqual(problemi_sorgente(percorso.read_text(encoding="utf-8")), [])

    def test_contratto_nel_registro_dei_contratti(self):
        sys.path.insert(0, str(ROOT))
        try:
            from scripts.verify_contract_registry import CONTRACT_MODULES
        finally:
            sys.path.remove(str(ROOT))
        self.assertIn("motore", CONTRACT_MODULES)


if __name__ == "__main__":
    unittest.main()
