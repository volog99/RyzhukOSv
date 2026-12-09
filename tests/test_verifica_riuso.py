from scripts.verifica_riuso import main, problemi

TESTA = (
    "# Prova\n\nCommit: abcdef1234567\n\n"
    "| Id | Modulo | Modo | Sorgente (file:riga) | Licenza | Nostro | Note |\n"
    "|---|---|---|---|---|---|---|\n"
)


def _doc(*righe: str, testa: str = TESTA) -> str:
    return testa + "\n".join(righe) + "\n"


def test_documento_valido_non_ha_problemi():
    testo = _doc(
        "| 1 | A | C | `src/a.ts:10-20` | MIT | no | ok |",
        "| 2 | B | R | `src/b.ts:5` | MIT | si | idea |",
        "| 3 | C | N | `src/c.ts:1` | MIT | no | troppo legato a Next.js |",
    )
    assert problemi(testo) == []


def test_riga_senza_file_riga_e_un_problema():
    testo = _doc("| 1 | A | R | `src/a.ts` | MIT | no | idea |")
    assert any("file:riga" in p for p in problemi(testo))


def test_riga_c_senza_licenza_e_un_problema():
    for licenza in ("", "—", "-"):
        testo = _doc(f"| 1 | A | C | `src/a.ts:3` | {licenza} | no | ok |")
        assert any("licenza" in p for p in problemi(testo)), licenza


def test_riga_r_senza_licenza_e_permessa():
    assert problemi(_doc("| 1 | A | R | `src/a.ts:3` |  | no | idea |")) == []


def test_modo_sconosciuto_e_un_problema():
    assert any("modo" in p for p in problemi(_doc("| 1 | A | X | `a.ts:1` | MIT | no | ok |")))


def test_nessun_pezzo_utile_vuole_il_motivo():
    assert any("motivo" in p for p in problemi(_doc("| 1 | A | N | `a.ts:1` | MIT | no |  |")))


def test_documento_senza_righe_o_senza_commit_fallisce():
    assert problemi(TESTA)
    assert any(
        "commit" in p.lower()
        for p in problemi(
            _doc(
                "| 1 | A | R | `a.ts:1` | | no | x |",
                testa=TESTA.replace("Commit: abcdef1234567", ""),
            )
        )
    )


def test_main_esce_con_uno_e_nomina_il_file(tmp_path, capsys):
    cattivo = tmp_path / "x.md"
    cattivo.write_text(_doc("| 1 | A | R | `a.ts` | | no | x |"), encoding="utf-8")
    buono = tmp_path / "y.md"
    buono.write_text(_doc("| 1 | A | R | `a.ts:2` | | no | x |"), encoding="utf-8")
    assert main([str(buono)]) == 0
    assert main([str(buono), str(cattivo)]) == 1
    assert "x.md" in capsys.readouterr().err


def test_file_mancante_non_passa(tmp_path):
    assert main([str(tmp_path / "non-esiste.md")]) == 1
    assert main([]) == 1


def test_commit_in_elenco_puntato_va_bene():
    testa = TESTA.replace("Commit: abcdef1234567", "- Commit: abcdef1234567 (ramo main)")
    assert problemi(_doc("| 1 | A | R | `a.ts:1` | | no | x |", testa=testa)) == []
