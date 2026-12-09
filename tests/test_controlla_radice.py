from scripts.controlla_radice import bozze, main


def test_blocca_le_bozze_nella_radice():
    assert bozze(["README.md", "pr-s04.md", "pr.md", "docs/pr-x.md"]) == ["pr-s04.md", "pr.md"]


def test_elenco_vuoto_non_blocca():
    assert bozze([]) == []
    assert main(["README.md", "docs/pr-x.md"]) == 0


def test_main_esce_con_uno_e_nomina_il_file(capsys):
    assert main(["pr-s09.md"]) == 1
    assert "pr-s09.md" in capsys.readouterr().err
