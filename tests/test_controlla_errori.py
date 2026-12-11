"""Controllo del registro degli errori: le voci Grave e Critico citano un controllo che esiste davvero."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "controlla_errori", Path(__file__).resolve().parents[1] / "scripts" / "controlla_errori.py"
)
assert _spec and _spec.loader
ce = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ce)

HEADER = "| # | Errore | Gravità | Fase/Task | Regola applicata |\n|---|---|---|---|---|\n"


def _repo(tmp_path: Path, rows: str, agents: str = "") -> Path:
    folder = tmp_path / "docs" / "ottimizzazione"
    folder.mkdir(parents=True)
    (folder / "errori-x1.md").write_text(HEADER + rows, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_vero.py").write_text(
        "def test_esiste():\n    pass\n", encoding="utf-8"
    )
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "vero.sh").write_text("", encoding="utf-8")
    (tmp_path / "scripts" / "controllo.py").write_text("", encoding="utf-8")
    (tmp_path / ".githooks").mkdir()
    (tmp_path / ".githooks" / "pre-push").write_text(
        "python -I scripts/controllo.py\n", encoding="utf-8"
    )
    (tmp_path / "ryzhuk_os").mkdir()
    (tmp_path / "ryzhuk_os" / "modulo.py").write_text("", encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text(agents, encoding="utf-8")
    return folder


def _problems(tmp_path, rows, agents=""):
    folder = _repo(tmp_path, rows, agents)
    return ce.check_controls(ce.registry_files(folder), tmp_path)


def test_grave_con_controllo_esistente_passa(tmp_path):
    rows = (
        "| 1 | a | Grave | X | Controllo: `tests/test_vero.py` |\n"
        "| 2 | b | Critico | X | si ferma in `ryzhuk_os/modulo.py`. Controllo: `controllo.py` |\n"
        "| 3 | c | Grave | X | Controllo: hook `.githooks/pre-push` |\n"
        "| 4 | d | Grave | X | Controllo: test `test_esiste` |\n"
        "| 5 | e | Grave | X | Controllo: `test_vero.py::test_esiste` |\n"
        "| 6 | f | Medio | X | solo regola scritta |\n"
    )
    assert _problems(tmp_path, rows) == []


def test_grave_senza_controllo_e_rosso(tmp_path):
    rows = "| 1 | a | Grave | X | si sta attenti, vedi `ryzhuk_os/modulo.py` |\n"
    (problem,) = _problems(tmp_path, rows)
    assert "errori-x1.md:3" in problem and "senza controllo" in problem


def test_file_citato_senza_indicazione_controllo_non_conta(tmp_path):
    rows = (
        "| 1 | a | Grave | X | lo provano `tests/test_vero.py` e `controllo.py` |\n"
        "| 2 | b | Critico | X | `controllo.py` qui. Controllo: `ryzhuk_os/modulo.py` |\n"
    )
    problems = _problems(tmp_path, rows)
    assert len(problems) == 2 and all("senza controllo" in p for p in problems)


def test_nessun_controllo_senza_motivo_e_rosso(tmp_path):
    rows = "| 7 | a | Grave | X | si sta attenti. Nessun controllo |\n"
    (problem,) = _problems(tmp_path, rows, agents="(errori-x1 7)\n")
    assert "motivo" in problem


def test_script_che_non_gira_da_solo_non_conta(tmp_path):
    rows = "| 1 | a | Grave | X | Controllo: `scripts/vero.sh`, che si lancia a mano |\n"
    (problem,) = _problems(tmp_path, rows)
    assert "senza controllo" in problem


def test_nome_citato_inesistente_e_rosso(tmp_path):
    rows = (
        "| 1 | a | Grave | X | Controllo: `tests/test_vero.py` e `tests/test_sparito.py` |\n"
        "| 2 | b | Critico | X | Controllo: `test_vero.py::test_mai_scritto` |\n"
        "| 3 | c | Grave | X | `fantasma.py`. Controllo: `scripts/vero.sh` |\n"
    )
    problems = [p for p in _problems(tmp_path, rows) if "non esiste" in p]
    assert len(problems) == 3
    assert "tests/test_sparito.py" in problems[0]
    assert "test_mai_scritto" in problems[1]
    assert "fantasma.py" in problems[2]


def test_nessun_controllo_solo_se_riportato_in_agents(tmp_path):
    rows = "| 7 | a | Grave | X | Nessun controllo: revisione a mano |\n"
    (problem,) = _problems(tmp_path, rows)
    assert "AGENTS.md" in problem and "errori-x1 7" in problem
    assert _problems(tmp_path / "b", rows, agents="- regola a mano (errori-x1 7)\n") == []


def test_registro_reale_in_ordine():
    root = Path(__file__).resolve().parents[1]
    assert ce.check_controls(ce.registry_files(), root) == []
