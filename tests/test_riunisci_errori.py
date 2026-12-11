"""Riunione del registro degli errori: i riferimenti in AGENTS.md seguono la voce rinumerata."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "riunisci_errori", Path(__file__).resolve().parents[1] / "scripts" / "riunisci_errori.py"
)
assert _spec and _spec.loader
ri = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ri)

HEADER = "| # | Errore | Gravità | Fase/Task | Regola applicata |\n|---|---|---|---|---|\n"


def test_la_rinumerazione_riscrive_i_riferimenti_in_agents(tmp_path):
    folder = tmp_path / "docs" / "ottimizzazione"
    folder.mkdir(parents=True)
    (folder / "errori.md").write_text(
        HEADER + "| 7 | vecchia | Medio | X | r |\n", encoding="utf-8"
    )
    (folder / "errori-ab.md").write_text(
        HEADER + "| 1 | a | Grave | X | Nessun controllo: a mano |\n| 2 | b | Medio | X | r |\n",
        encoding="utf-8",
    )
    (folder / "errori-cd.md").write_text(HEADER + "| 1 | c | Medio | X | r |\n", encoding="utf-8")
    agents = tmp_path / "AGENTS.md"
    agents.write_text(
        "- a mano (errori-ab 1); vedi errori-ab 2 ed errori-cd 1, non errori-ab 12.\n",
        encoding="utf-8",
    )
    assert ri.merge(folder) == 3
    assert agents.read_text(encoding="utf-8") == (
        "- a mano (errori 8); vedi errori 9 ed errori 10, non errori-ab 12.\n"
    )


def test_voce_gia_riunita_prende_il_numero_esistente(tmp_path):
    folder = tmp_path / "docs" / "ottimizzazione"
    folder.mkdir(parents=True)
    (folder / "errori.md").write_text(HEADER + "| 7 | a | Medio | X | r |\n", encoding="utf-8")
    (folder / "errori-ab.md").write_text(HEADER + "| 3 | a | Medio | X | r |\n", encoding="utf-8")
    agents = tmp_path / "AGENTS.md"
    agents.write_text("(errori-ab 3)\n", encoding="utf-8")
    assert ri.merge(folder) == 0
    assert agents.read_text(encoding="utf-8") == "(errori 7)\n"


def test_senza_agents_la_riunione_funziona(tmp_path):
    folder = tmp_path / "docs" / "ottimizzazione"
    folder.mkdir(parents=True)
    (folder / "errori.md").write_text(HEADER, encoding="utf-8")
    (folder / "errori-ab.md").write_text(HEADER + "| 1 | a | Medio | X | r |\n", encoding="utf-8")
    assert ri.merge(folder) == 1
    assert not (tmp_path / "AGENTS.md").exists()
