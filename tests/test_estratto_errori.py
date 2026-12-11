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


_TESTA = "| # | Errore | Gravità | Fase/Task | Regola applicata |\n|---|---|---|---|---|\n"


def test_solo_il_registro_e_le_voci_superate_dal_registro(tmp_path):
    """L'estratto nasce dal solo errori.md: i file per tappa restano fuori (niente conflitti tra tappe)."""
    tappa = _TESTA + "| 1 | racconto | Medio | PV3 | Supera le voci 2 e 3: solo in CI |\n"
    (tmp_path / "errori.md").write_text(REGISTRO, encoding="utf-8")
    (tmp_path / "errori-pv3.md").write_text(tappa, encoding="utf-8")
    assert ee.main([], tmp_path) == 0
    assert (tmp_path / "regole-errori.md").read_text(encoding="utf-8") == ee.estratto(REGISTRO)
    assert "pv3" not in ee.estratto(REGISTRO) and "usa `a" in ee.estratto(REGISTRO)
    superato = REGISTRO + "| 4 | racconto | Medio | PV3 | Supera le voci 2 e 3: solo in CI |\n"
    testo = ee.estratto(superato)
    assert "- 4 [Medio] Supera le voci 2 e 3: solo in CI" in testo
    assert "usa `a" not in testo and "regola critica" not in testo


def test_superate_solo_con_le_voci_o_la_voce():
    voce = REGISTRO + "| 30 | racconto | Grave | T | spezza se l'output supera 30 KB |\n"
    voce += "| 4 | racconto | Medio | T | se il file supera 3 righe, leggi a pezzi |\n"
    assert "regola critica" in ee.estratto(voce) and "- 30 [Grave]" in ee.estratto(voce)
    assert "regola critica" not in ee.estratto(voce + "| 5 | r | Medio | T | Supera la voce 3 |\n")


def test_dopo_la_riunione_la_voce_supera_le_regole(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "riunisci_errori", ROOT / "scripts" / "riunisci_errori.py"
    )
    ri = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ri)
    registro = _TESTA + "| 1 | racconto | Medio | T1 | mypy in locale |\n"
    registro += "| 2 | racconto | Grave | T2 | regola che resta |\n"
    (tmp_path / "errori.md").write_text("# Registro\n\n" + registro, encoding="utf-8")
    tappa = _TESTA + "| 1 | racconto | Medio | PV3 | Supera la voce 1: mypy solo in CI |\n"
    (tmp_path / "errori-pv3.md").write_text(tappa, encoding="utf-8")
    assert ri.merge(tmp_path) == 1
    assert ee.main([], tmp_path) == 0
    testo = (tmp_path / "regole-errori.md").read_text(encoding="utf-8")
    assert "- 3 [Medio] Supera la voce 1: mypy solo in CI" in testo
    assert "mypy in locale" not in testo and "- 2 [Grave] regola che resta" in testo


def test_estratto_del_repo_aggiornato():
    """Se fallisce: python -I scripts/estratto_errori.py (errori.md è cambiato)."""
    assert ee.main(["--controlla"]) == 0
