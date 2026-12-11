"""MC0, criteri 1, 2 e 12 (in parte): la tabella dei nodi copre ogni uscita della tabella
delle uscite, le uscite tolte sono segnate, e gli id dei nodi sono validi anche per nomi
liberi (spazi, punti, nomi lunghi)."""

import re
from pathlib import Path

import pytest

from ryzhuk_os.connection_nodes import (
    NODES,
    REMOVED_EXITS,
    instance_id,
    node_for,
    unknown_id,
)
from ryzhuk_os.contracts.connection_map import GROUPS, NODE_ID

USCITE = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "superpowers"
    / "specs"
    / "2026-12-09-progetti-uscite.md"
)
RIGA = re.compile(r"^\| ([AB]\d+) \|", re.MULTILINE)


def _testo() -> str:
    return USCITE.read_text(encoding="utf-8")


def _righe(testo: str) -> dict[str, str]:
    righe = {}
    for riga in testo.splitlines():
        trovato = RIGA.match(riga)
        if trovato:
            righe[trovato.group(1)] = riga
    return righe


def senza_nodo(testo: str) -> list[str]:
    """ID della tabella delle uscite che non hanno nodo e non sono fra le tolte."""
    coperte = {uscita for nodo in NODES for uscita in nodo.exits}
    return [i for i in _righe(testo) if i not in coperte and i not in REMOVED_EXITS]


def test_ogni_uscita_ha_un_nodo():
    assert senza_nodo(_testo()) == []


def test_una_riga_nuova_senza_nodo_viene_segnalata():
    assert senza_nodo(_testo() + "\n| A99 | x |\n") == ["A99"]


def test_le_uscite_tolte_sono_tolte_nella_tabella():
    righe = _righe(_testo())
    assert REMOVED_EXITS == {"B7": "ganci in uscita tolti (G1, #63)"}
    for uscita in REMOVED_EXITS:
        assert "TOLTA" in righe[uscita]
        assert all(uscita not in nodo.exits for nodo in NODES)


def test_ogni_uscita_dei_nodi_esiste_nella_tabella():
    righe = _righe(_testo())
    for nodo in NODES:
        assert nodo.exits, nodo.node_id
        for uscita in nodo.exits:
            assert uscita in righe, (nodo.node_id, uscita)


def test_gruppi_id_e_descrizioni():
    visti = set()
    for nodo in NODES:
        assert nodo.group in GROUPS
        assert NODE_ID.fullmatch(nodo.node_id)
        assert ":" not in nodo.node_id
        assert nodo.node_id not in visti
        visti.add(nodo.node_id)
        assert nodo.name.strip() and nodo.sends.strip() and nodo.receives.strip()
        assert nodo.on_when.strip()
    non_misurabili = {n.node_id for n in NODES if not n.measurable}
    assert non_misurabili == {"agents-cli", "shell"}
    a_istanze = {n.node_id for n in NODES if n.per_instance}
    assert a_istanze == {"provider", "mcp"}


@pytest.mark.parametrize(
    ("uscita", "istanza", "atteso"),
    [
        ("A1", "ollama", "ollama"),
        ("A1", " Ollama ", "ollama"),
        ("A1", "anthropic", "provider:anthropic"),
        ("A5", "deepseek", "provider:deepseek"),
        ("A6", "openai", "provider:openai"),
        ("A2", "", "agents-cli"),
        ("A3", "", "agents-cli"),
        ("A4", "", "ollama"),
        ("A7", "", "ollama"),
        ("A8", "", "ollama"),
        ("A9", "", "ollama"),
        ("B1", "github", "mcp:github"),
        ("B2", "notion", "mcp:notion"),
        ("B3", "", "mcp-server"),
        ("B4", "", "assistant"),
        ("B5", "", "telegram"),
        ("B6", "", "alerts"),
        ("B8", "", "otlp"),
        ("B9", "", "a2a"),
        ("B10", "", "shell"),
        ("B11", "", "shell"),
        ("B12", "", "desktop"),
        ("B13", "", "sso"),
    ],
)
def test_node_for(uscita, istanza, atteso):
    assert node_for(uscita, istanza) == atteso
    assert NODE_ID.fullmatch(atteso)


@pytest.mark.parametrize(
    ("uscita", "istanza"),
    [("A1", ""), ("A5", ""), ("A6", ""), ("B1", ""), ("B2", ""), ("B7", ""), ("Z1", "")],
)
def test_node_for_rifiuta(uscita, istanza):
    with pytest.raises(ValueError):
        node_for(uscita, istanza)


def test_ogni_uscita_della_tabella_si_risolve():
    for uscita in _righe(_testo()):
        if uscita in REMOVED_EXITS:
            continue
        assert NODE_ID.fullmatch(node_for(uscita, "x"))


def test_instance_id_con_nomi_liberi():
    semplice = instance_id("mcp", "github")
    assert semplice == "mcp:github"
    punto = instance_id("mcp", "My Server.v2")
    lungo = instance_id("mcp", "a" * 200)
    uno = instance_id("mcp", "my-server")
    due = instance_id("mcp", "my.server")
    tre = instance_id("mcp", "my server")
    tutti = [punto, lungo, uno, due, tre]
    for valore in tutti:
        assert NODE_ID.fullmatch(valore), valore
        assert valore.startswith("mcp:")
    assert len(set(tutti)) == len(tutti)
    assert uno == "mcp:my-server"
    assert re.fullmatch(r"mcp:my-server-v2-[0-9a-f]{8}", punto)
    # stesso nome, stesso id
    assert instance_id("mcp", "My Server.v2") == punto


@pytest.mark.parametrize("nome", ["", "   ", "...", "/"])
def test_instance_id_nome_senza_caratteri_utili(nome):
    if not nome.strip():
        with pytest.raises(ValueError):
            instance_id("mcp", nome)
    else:
        assert NODE_ID.fullmatch(instance_id("mcp", nome))


def test_instance_id_prefisso_sconosciuto():
    with pytest.raises(ValueError):
        instance_id("ollama", "x")


def test_unknown_id():
    assert unknown_id(0) == "unknown-0"
    assert unknown_id(12) == "unknown-12"
    assert NODE_ID.fullmatch(unknown_id(3))
    for sbagliato in (-1, True, "1"):
        with pytest.raises(ValueError):
            unknown_id(sbagliato)


def test_nessun_import_di_rete_o_archivio():
    sorgente = (
        Path(__file__).resolve().parents[1] / "ryzhuk_os" / "connection_nodes.py"
    ).read_text(encoding="utf-8")
    for vietato in ("httpx", "urllib", "socket", "requests", "store", "connectors", "Store"):
        assert not re.search(rf"^\s*(from|import)\s+\S*{vietato}", sorgente, re.MULTILINE), vietato
