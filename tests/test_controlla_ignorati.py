from scripts.controlla_ignorati import da_segnalare, main


def test_segnala_il_file_di_test_ignorato():
    assert da_segnalare(["tests/_guardia_rete.py", "ryzhuk_os/_x.py"]) == [
        "tests/_guardia_rete.py",
        "ryzhuk_os/_x.py",
    ]


def test_ignora_cache_e_cartelle_fuori_controllo():
    elenco = [
        "tests/__pycache__/a.pyc",
        "ryzhuk_os/__pycache__/b.cpython-310.pyc",
        "data/x.db",
        "ryzhuk_os/data/y",
    ]
    assert da_segnalare(elenco) == []


def test_elenco_vuoto_non_blocca():
    assert da_segnalare([]) == []
    assert main(["tests/__pycache__/a.pyc"]) == 0


def test_main_esce_con_uno_e_nomina_il_file(capsys):
    assert main(["tests/_guardia_rete.py"]) == 1
    assert "_guardia_rete.py" in capsys.readouterr().err
