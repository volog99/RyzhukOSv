"""scripts/estratto_errori.py: estratto delle regole utili di errori.md, sempre aggiornato."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "estratto_errori", ROOT / "scripts" / "estratto_errori.py"
)
ee = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ee)

REGISTRO = """# Registro
| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | racconto lungo | Banale | T1 | regola banale |
| 2 | racconto | Medio | T2 | usa `a \\| b` |
| 3 | racconto | Critico | T3 | regola critica |
| x | riga rotta | Grave |
"""


def test_estratto_solo_regole_utili_senza_racconto():
    e = ee.estratto(REGISTRO)
    assert "- 2 [Medio] usa `a | b`" in e
    assert "- 3 [Critico] regola critica" in e
    corpo = e[len(ee.INTESTAZIONE) :]
    assert "banale" not in corpo and "racconto" not in corpo and "rotta" not in corpo


def test_valori_vuoti_e_controllo(tmp_path):
    assert ee.estratto("").startswith("# Regole dagli errori")
    assert ee.main(["--controlla"], tmp_path) == 1  # né registro né estratto
    assert ee.main([], tmp_path) == 0
    assert ee.main(["--controlla"], tmp_path) == 0
    (tmp_path / "errori.md").write_text(REGISTRO, encoding="utf-8")
    assert ee.main(["--controlla"], tmp_path) == 1
    ee.main([], tmp_path)
    assert ee.main(["--controlla"], tmp_path) == 0


def test_voci_delle_tappe_entrano_e_superano_quelle_del_registro(tmp_path):
    tappa = (
        "| # | Errore | Gravità | Fase/Task | Regola applicata |\n|---|---|---|---|---|\n"
        "| 1 | racconto | Medio | PV3 | Supera le voci 2 e 3: solo in CI |\n"
        "| 2 | racconto | Banale | PV3 | regola banale |\n"
    )
    testo = ee.estratto(REGISTRO, {"pv3": tappa})
    assert "- pv3-1 [Medio] Supera le voci 2 e 3: solo in CI" in testo
    assert "usa `a" not in testo and "regola critica" not in testo and "regola banale" not in testo
    assert ee.estratto(REGISTRO, {}) == ee.estratto(REGISTRO)
    (tmp_path / "errori.md").write_text(REGISTRO, encoding="utf-8")
    (tmp_path / "errori-pv3.md").write_text(tappa, encoding="utf-8")
    assert ee.main([], tmp_path) == 0
    assert "pv3-1" in (tmp_path / "regole-errori.md").read_text(encoding="utf-8")


def test_estratto_del_repo_aggiornato():
    """Se fallisce: python -I scripts/estratto_errori.py (errori.md è cambiato)."""
    assert ee.main(["--controlla"]) == 0
