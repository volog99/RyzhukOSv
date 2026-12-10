"""Cuciture di `egress` (tappa PG0b-2b): nomi sensibili unici, copia filtrata
delle strutture, `refresh` dopo i salvataggi dell'archivio, aggancio all'avvio.

Solo dati finti in cartelle temporanee: mai `data/` vera, nessuna rete.
"""

import ast
from pathlib import Path

import pytest

from ryzhuk_os import egress
from ryzhuk_os.store import Store

SERVER = Path(__file__).resolve().parents[1] / "ryzhuk_os" / "server.py"


@pytest.mark.parametrize(
    "name",
    [
        "password",
        "api_key",
        "apiKey",
        "api-key",
        "X-Auth-Token",
        "Authorization",
        "client_secret",
        "private_key",
        "privateKeyId",
        "bearer",
        "pwd",
        "dbpwd",
        "credential",
        "accesstoken",
        "encryptionkey",
        "refresh_tokens",
    ],
)
def test_nomi_sensibili(name):
    assert egress.is_sensitive_name(name)


@pytest.mark.parametrize(
    "name", ["author", "keyword", "keyboard", "monkey", "passaggio", "spinta", "type", ""]
)
def test_nomi_innocui(name):
    assert not egress.is_sensitive_name(name)


def test_nome_non_testo_non_rompe():
    assert egress.is_sensitive_name(None) is False
    assert egress.is_sensitive_name(3) is False


def test_hub_usa_l_elenco_unico():
    from ryzhuk_os import hub

    assert not hasattr(hub, "_SENSITIVE_NAMES")
    assert not hasattr(hub, "_sensitive_name")
    src = Path(hub.__file__).read_text(encoding="utf-8")
    assert "egress.is_sensitive_name" in src


def test_map_strings_copia_e_salta_le_chiavi():
    valore = {
        "a": "x",
        "b": ["y", {"c": "z"}, 3, None],
        "image": {"data": "non-toccare"},
        "t": ("w",),
    }
    out = egress.map_strings(valore, str.upper, skip=("image",))
    assert out == {
        "a": "X",
        "b": ["Y", {"c": "Z"}, 3, None],
        "image": {"data": "non-toccare"},
        "t": ["W"],
    }
    assert valore["a"] == "x"  # l'originale resta com'era


@pytest.mark.parametrize("vuoto", [None, "", {}, [], 0])
def test_map_strings_valori_vuoti(vuoto):
    assert egress.map_strings(vuoto, str.upper) == vuoto


def test_map_strings_annidamento_profondissimo():
    deep: dict = {"fondo": "x"}
    for _ in range(2000):
        deep = {"l": deep}
    out = egress.map_strings(deep, str.upper)
    livello = 0
    while isinstance(out, dict):
        out = out["l"] if "l" in out else out["fondo"]
        livello += 1
    assert out == egress.RISERVATO
    assert livello <= egress.MAX_PROFONDITA + 1


@pytest.fixture
def archivio(tmp_path):
    store = Store(tmp_path / "hub.sqlite3")
    egress.configure(store=store, roots=lambda: [], data_dir=tmp_path / "d")
    yield store
    egress.configure()


def test_credenziale_nuova_filtrata_subito(archivio):
    segreto = "sk-NUOVO-SEGRETO-finto-1234"
    assert egress.outbound("a " + segreto, "A1") == "a " + segreto  # cache piena
    cred = archivio.add_credential("openai", "prova", segreto)
    assert egress.outbound("a " + segreto, "A1") == "a " + egress.RISERVATO
    archivio.delete_credential(cred["id"])
    assert egress.outbound("a " + segreto, "A1") == "a " + segreto


@pytest.mark.parametrize("chiave", egress.IMPOSTAZIONI_SEGRETE)
def test_impostazione_segreta_nuova_filtrata_subito(archivio, chiave):
    segreto = "MARCATORE-impostazione-finta-987"
    assert egress.outbound(segreto, "B5") == segreto
    archivio.set_setting(chiave, segreto)
    assert egress.outbound(segreto, "B5") == egress.RISERVATO
    archivio.delete_setting(chiave)
    assert egress.outbound(segreto, "B5") == segreto


def test_impostazione_comune_non_svuota_la_cache(archivio, monkeypatch):
    chiamate = []
    monkeypatch.setattr(egress, "refresh", lambda: chiamate.append(1))
    archivio.set_setting("tema", "scuro")
    archivio.delete_setting("tema")
    assert chiamate == []
    archivio.set_setting("smtp_password", "")
    assert chiamate == [1]


def test_server_aggancia_il_filtro_all_avvio():
    """`server.py` chiama `egress.configure(STORE, <radici con project_root e ROOT>)`
    a livello di modulo, dopo aver creato `STORE`."""
    albero = ast.parse(SERVER.read_text(encoding="utf-8"))
    trovate = []
    for nodo in albero.body:
        if not isinstance(nodo, ast.Expr) or not isinstance(nodo.value, ast.Call):
            continue
        chiamata = nodo.value
        if ast.unparse(chiamata.func) != "egress.configure":
            continue
        trovate.append(ast.unparse(chiamata))
    assert len(trovate) == 1, trovate
    testo = trovate[0]
    assert testo.startswith("egress.configure(STORE")
    assert "project_root()" in testo and "ROOT" in testo
