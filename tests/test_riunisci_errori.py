"""`riunisci_errori.py` rinumera le voci: i riferimenti «errori-<tappa> <n>» di AGENTS.md seguono la voce."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HEADER = "| # | Errore | Gravità | Fase/Task | Regola applicata |\n|---|---|---|---|---|\n"
GIA = "| 1 | vecchio | Grave | A | Nessun controllo: a mano |\n"


def test_i_riferimenti_in_agents_seguono_la_voce_riunita(tmp_path):
    folder = tmp_path / "docs" / "ottimizzazione"
    folder.mkdir(parents=True)
    (folder / "errori.md").write_text(HEADER + GIA, encoding="utf-8")
    (folder / "errori-x1.md").write_text(
        HEADER + "| 1 | nuovo | Grave | X | Nessun controllo: a mano |\n"
        "| 2 | doppio | Banale | X | r |\n"
        "| 3 | vecchio | Grave | A | Nessun controllo: a mano |\n",
        encoding="utf-8",
    )
    agents = tmp_path / "AGENTS.md"
    agents.write_text(
        "- regola (errori 1)\n- regola nuova (errori-x1 1)\n- già riunita (errori-x1 3)\n- errori-x10 1\n",
        encoding="utf-8",
    )
    riunisci = _load("riunisci_errori")
    assert riunisci.merge(folder) == 2
    text = agents.read_text(encoding="utf-8")
    assert "(errori 2)" in text and "errori-x1 1" not in text
    assert (
        "già riunita (errori 1)" in text
    )  # voce già presente: prende il numero che ha in errori.md
    assert "errori-x10 1" in text  # un'altra tappa non si tocca
    controlla = _load("controlla_errori")
    assert controlla.check_controls(controlla.registry_files(folder), tmp_path) == []
