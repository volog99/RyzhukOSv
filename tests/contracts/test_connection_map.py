"""MC0, criteri 1 e 12 (in parte): i sette contratti della mappa delle connessioni fanno
andata e ritorno, passano lo schema e rifiutano gli esempi non validi; il tick porta solo
numeri e id di nodo."""

import json
from pathlib import Path

import jsonschema
import pytest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.connection_map import (
    ERROR_KINDS,
    GROUPS,
    ISO,
    NODE_ID,
    SLOW_MS,
    ConnectionChain,
    ConnectionDetail,
    ConnectionEdge,
    ConnectionGraph,
    ConnectionNode,
    ConnectionSeries,
    ConnectionTick,
)

SCHEMA = json.loads(
    (
        Path(__file__).resolve().parents[2] / "schemas" / "contracts" / "connection-map.schema.json"
    ).read_text(encoding="utf-8")
)


def valida(nome: str, dati: dict) -> None:
    jsonschema.validate(dati, {"$ref": f"#/$defs/{nome}", "$defs": SCHEMA["$defs"]})


def nodo(**cambi) -> ConnectionNode:
    dati = dict(
        node_id="provider:anthropic",
        name="Anthropic",
        group="modelli",
        on=True,
        last_contact="2026-12-11T10:00:00Z",
        domain="",
        measurable=True,
    )
    dati.update(cambi)
    return ConnectionNode(**dati)


def arco(**cambi) -> ConnectionEdge:
    dati = dict(
        node_id="provider:anthropic",
        up_bps=120.5,
        down_bps=800,
        bytes_out=4096,
        bytes_in=20480,
        requests_ok=3,
        requests_slow=1,
        requests_error=0,
    )
    dati.update(cambi)
    return ConnectionEdge(**dati)


def catena(**cambi) -> ConnectionChain:
    dati = dict(source="mcp:github", target="provider:anthropic", calls=2)
    dati.update(cambi)
    return ConnectionChain(**dati)


def grafo(**cambi) -> ConnectionGraph:
    dati = dict(
        generated_at="2026-12-11T10:00:05Z",
        nodes=(
            nodo(),
            nodo(
                node_id="unknown-1",
                name="Sconosciuto",
                group="servizi",
                domain="example.co.uk",
                on=False,
                last_contact="",
            ),
        ),
        edges=(arco(),),
        chains=(catena(),),
        meter_errors=0,
    )
    dati.update(cambi)
    return ConnectionGraph(**dati)


def dettaglio(**cambi) -> ConnectionDetail:
    dati = dict(
        node_id="provider:anthropic",
        sends="prompt e messaggi della conversazione",
        receives="risposte del modello",
        bytes_out_today=10,
        bytes_in_today=20,
        bytes_out_month=100,
        bytes_in_month=200,
        redacted_month=3,
        last_contact="2026-12-11T10:00:00Z",
        latency_median_ms=350.0,
        latency_p95_ms=1800,
        errors={"timeout": 1, "http_5xx": 2},
        spent_month_eur=1.25,
        modules=("providers", "completion"),
        measurable=True,
    )
    dati.update(cambi)
    return ConnectionDetail(**dati)


def serie(**cambi) -> ConnectionSeries:
    dati = dict(
        node_id="ollama",
        bucket="minute",
        points=(
            {"at": "2026-12-11T10:00:00Z", "bytesOut": 1, "bytesIn": 2, "errors": 0},
            {"at": "2026-12-11T10:01:00Z", "bytesOut": 3, "bytesIn": 4, "errors": 1},
        ),
    )
    dati.update(cambi)
    return ConnectionSeries(**dati)


def tick(**cambi) -> ConnectionTick:
    dati = dict(at="2026-12-11T10:00:07Z", edges=(arco(),), chains=(catena(),))
    dati.update(cambi)
    return ConnectionTick(**dati)


ESEMPI = [
    ("connection-node", nodo),
    ("connection-edge", arco),
    ("connection-chain", catena),
    ("connection-graph", grafo),
    ("connection-detail", dettaglio),
    ("connection-series", serie),
    ("connection-tick", tick),
]


def test_costanti():
    assert ERROR_KINDS == ("timeout", "rifiutato", "rete", "http_4xx", "http_5xx")
    assert GROUPS == (
        "modelli",
        "agenti",
        "strumenti",
        "canali",
        "osservabilita",
        "locale",
        "servizi",
    )
    assert SLOW_MS == 2000
    for buono in ("ollama", "provider:anthropic", "mcp:my-server-v2-0a1b2c3d", "unknown-4"):
        assert NODE_ID.fullmatch(buono)
    for cattivo in ("", "Ollama", "a/b", "a.b", "p:x?y", "p:" + "x" * 65, "-a", "p:"):
        assert not NODE_ID.fullmatch(cattivo)


@pytest.mark.parametrize(("tipo", "fa"), ESEMPI)
def test_andata_e_ritorno_e_schema(tipo, fa):
    oggetto = fa()
    dati = oggetto.to_dict()
    valida(tipo, dati)
    jsonschema.validate(dati, SCHEMA)
    assert type(oggetto).from_dict(dati) == oggetto
    busta = encode_contract(oggetto)
    assert busta["contractType"] == tipo
    assert decode_contract(busta) == oggetto


def test_valori_vuoti_validi():
    vuoto = ConnectionGraph(generated_at="2026-12-11T10:00:00Z")
    dati = vuoto.to_dict()
    valida("connection-graph", dati)
    assert dati["nodes"] == [] and dati["edges"] == [] and dati["chains"] == []
    assert dati["meterErrors"] == 0
    assert ConnectionGraph.from_dict(dati) == vuoto
    t = ConnectionTick(at="2026-12-11T10:00:00Z")
    valida("connection-tick", t.to_dict())
    d = ConnectionDetail(node_id="ollama", sends="x", receives="y")
    dd = d.to_dict()
    valida("connection-detail", dd)
    assert dd["latencyMedianMs"] is None and dd["spentMonthEur"] is None
    assert dd["errors"] == {k: 0 for k in ERROR_KINDS}
    s = ConnectionSeries(node_id="ollama", bucket="hour")
    valida("connection-series", s.to_dict())


def test_dettaglio_errori_completati_a_zero():
    errori = dettaglio().to_dict()["errors"]
    assert list(errori) == list(ERROR_KINDS)
    assert errori["timeout"] == 1 and errori["rete"] == 0


def test_dominio_solo_per_nodi_sconosciuti():
    assert nodo(node_id="unknown-2", domain="example.com").domain == "example.com"
    with pytest.raises(ContractValidationError):
        nodo(domain="example.com")
    for cattivo in ("tunnel.example.com/x", "Example.com", "example.com?x=1", "a b.com"):
        with pytest.raises(ContractValidationError):
            nodo(node_id="unknown-2", domain=cattivo)
    dati = nodo().to_dict()
    dati["domain"] = "example.com"
    with pytest.raises(jsonschema.ValidationError):
        valida("connection-node", dati)


# (fabbrica, tipo, campo python, chiave json, valore non valido)
NON_VALIDI = [
    (nodo, "connection-node", "node_id", "nodeId", "provider/anthropic"),
    (nodo, "connection-node", "node_id", "nodeId", "api.example.com"),
    (nodo, "connection-node", "group", "group", "misteri"),
    (nodo, "connection-node", "name", "name", "  "),
    (nodo, "connection-node", "on", "on", "si"),
    (arco, "connection-edge", "bytes_out", "bytesOut", -1),
    (arco, "connection-edge", "up_bps", "upBps", -0.5),
    (arco, "connection-edge", "requests_error", "requestsError", 1.5),
    (catena, "connection-chain", "target", "target", "https://x"),
    (catena, "connection-chain", "calls", "calls", -2),
    (grafo, "connection-graph", "meter_errors", "meterErrors", -1),
    (dettaglio, "connection-detail", "errors", "errors", {"panico": 1}),
    (dettaglio, "connection-detail", "errors", "errors", {"timeout": -1}),
    (dettaglio, "connection-detail", "bytes_in_month", "bytesInMonth", -5),
    (dettaglio, "connection-detail", "latency_p95_ms", "latencyP95Ms", -1),
    (dettaglio, "connection-detail", "spent_month_eur", "spentMonthEur", -0.01),
    (dettaglio, "connection-detail", "modules", "modules", ("ryzhuk_os/providers.py",)),
    (serie, "connection-series", "bucket", "bucket", "second"),
    (serie, "connection-series", "node_id", "nodeId", "a?b"),
    (tick, "connection-tick", "at", "at", ""),
]


@pytest.mark.parametrize(("fa", "tipo", "campo", "chiave", "valore"), NON_VALIDI)
def test_non_validi_rifiutati_da_classe_e_schema(fa, tipo, campo, chiave, valore):
    with pytest.raises(ContractValidationError):
        fa(**{campo: valore})
    dati = fa().to_dict()
    dati[chiave] = list(valore) if isinstance(valore, tuple) else valore
    with pytest.raises(jsonschema.ValidationError):
        valida(tipo, dati)


def test_punto_della_serie_con_byte_negativi():
    with pytest.raises(ContractValidationError):
        serie(points=({"at": "2026-12-11T10:00:00Z", "bytesOut": -1},))
    dati = serie().to_dict()
    dati["points"][0]["bytesOut"] = -1
    with pytest.raises(jsonschema.ValidationError):
        valida("connection-series", dati)


@pytest.mark.parametrize(("tipo", "fa"), ESEMPI)
def test_chiave_in_piu_rifiutata_dallo_schema(tipo, fa):
    dati = fa().to_dict()
    dati["altro"] = 1
    with pytest.raises(jsonschema.ValidationError):
        valida(tipo, dati)


@pytest.mark.parametrize("chiave", ["domain", "name", "group"])
def test_tick_rifiuta_domain_e_nomi(chiave):
    dati = tick().to_dict()
    dati["edges"][0][chiave] = "example.com"
    with pytest.raises(jsonschema.ValidationError):
        valida("connection-tick", dati)
    with pytest.raises(ContractValidationError):
        ConnectionTick.from_dict(dati)
    in_cima = tick().to_dict()
    in_cima[chiave] = "x"
    with pytest.raises(ContractValidationError):
        ConnectionTick.from_dict(in_cima)
    catene = tick().to_dict()
    catene["chains"][0][chiave] = "x"
    with pytest.raises(ContractValidationError):
        ConnectionTick.from_dict(catene)


@pytest.mark.parametrize("valore", [5, True, "x", {"a": 1}])
def test_tick_elenchi_non_validi(valore):
    for chiave in ("edges", "chains"):
        dati = tick().to_dict()
        dati[chiave] = valore
        with pytest.raises(ContractValidationError):
            ConnectionTick.from_dict(dati)


def test_tick_porta_solo_numeri_e_id():
    dati = tick().to_dict()
    for arco_ in dati["edges"]:
        for chiave, valore in arco_.items():
            assert chiave == "nodeId" or isinstance(valore, (int, float))
    for c in dati["chains"]:
        assert set(c) == {"source", "target", "calls", "schemaVersion"}


def test_grafo_accetta_dizionari_annidati():
    dati = grafo().to_dict()
    copia = ConnectionGraph(
        generated_at=dati["generatedAt"],
        nodes=dati["nodes"],
        edges=dati["edges"],
        chains=dati["chains"],
    )
    assert copia == grafo()
    with pytest.raises(ContractValidationError):
        ConnectionGraph(generated_at="2026-12-11T10:00:00Z", nodes=({"nodeId": 1},))
    with pytest.raises(ContractValidationError):
        ConnectionGraph(generated_at="2026-12-11T10:00:00Z", nodes="nodo")


DATE_NON_VALIDE = [
    "ieri",
    "2026-13-01T10:00:00Z",
    "2026-02-30T10:00:00Z",
    "2026-04-31T10:00:00Z",
    "2026-02-29T10:00:00Z",
    "1900-02-29T10:00:00Z",
    "0000-01-01T10:00:00Z",
    "2026-12-11T24:00:00Z",
    "2026-12-11T10:00:00",
    "2026-12-11",
    "2026-12-11T10:00:00.1234567Z",
]
CAMPI_DATA = [
    (nodo, "connection-node", "last_contact", "lastContact"),
    (grafo, "connection-graph", "generated_at", "generatedAt"),
    (dettaglio, "connection-detail", "last_contact", "lastContact"),
    (tick, "connection-tick", "at", "at"),
]


@pytest.mark.parametrize("valore", DATE_NON_VALIDE)
@pytest.mark.parametrize(("fa", "tipo", "campo", "chiave"), CAMPI_DATA)
def test_date_solo_iso_con_fuso(fa, tipo, campo, chiave, valore):
    with pytest.raises(ContractValidationError):
        fa(**{campo: valore})
    dati = fa().to_dict()
    dati[chiave] = valore
    with pytest.raises(jsonschema.ValidationError):
        valida(tipo, dati)
    if tipo == "connection-tick":
        with pytest.raises(ContractValidationError):
            ConnectionTick.from_dict(dati)


@pytest.mark.parametrize("valore", DATE_NON_VALIDE)
def test_data_del_punto_solo_iso(valore):
    with pytest.raises(ContractValidationError):
        serie(points=({"at": valore, "bytesOut": 1, "bytesIn": 1, "errors": 0},))
    dati = serie().to_dict()
    dati["points"][0]["at"] = valore
    with pytest.raises(jsonschema.ValidationError):
        valida("connection-series", dati)


def test_date_iso_ammesse_e_schema_con_formato():
    assert nodo(last_contact="").last_contact == ""
    assert dettaglio(last_contact="").last_contact == ""
    assert nodo(last_contact="2026-12-11T10:00:00.123+01:00").last_contact
    with pytest.raises(ContractValidationError):
        grafo(generated_at="")
    for nome, chiave in (
        ("connection-node", "lastContact"),
        ("connection-graph", "generatedAt"),
        ("connection-detail", "lastContact"),
        ("connection-point", "at"),
        ("connection-tick", "at"),
    ):
        assert "date-time" in json.dumps(SCHEMA["$defs"][nome]["properties"][chiave])


@pytest.mark.parametrize("ospite", ["localhost", "router", "192.168.1.10", "10.0.0.1", "::1"])
def test_dominio_vuoto_per_ip_e_nomi_senza_suffisso(ospite):
    """Per IP e nomi senza suffisso pubblico MC1 lascia `domain` vuoto: il nodo resta valido."""
    assert nodo(node_id="unknown-3", domain="").domain == ""
    with pytest.raises(ContractValidationError):
        nodo(node_id="unknown-3", domain=ospite)
    dati = nodo(node_id="unknown-3").to_dict()
    dati["domain"] = ospite
    with pytest.raises(jsonschema.ValidationError):
        valida("connection-node", dati)


@pytest.mark.parametrize(
    "istante",
    [
        "2026-12-11T10:00:00.1Z",
        "2026-12-11T10:00:00.12345+02:00",
        "2026-12-11T10:00:00.123456-05:30",
    ],
)
def test_date_con_frazioni_corte_anche_su_python_310(istante):
    t = tick(at=istante)
    valida("connection-tick", t.to_dict())
    assert t.at == istante


@pytest.mark.parametrize(
    "istante",
    [
        "2024-02-29T10:00:00Z",
        "2000-02-29T23:59:59.5+23:59",
        "0001-01-01T00:00:00Z",
        "2026-04-30T10:00:00.12-05:30",
    ],
)
def test_classe_e_schema_ammettono_le_stesse_date(istante):
    """Giorni limite del calendario: lo schema usa lo stesso pattern della classe."""
    assert tick(at=istante).at == istante
    assert nodo(last_contact=istante).last_contact == istante
    dati = serie().to_dict()
    dati["points"][0]["at"] = istante
    valida("connection-series", dati)
    for nome, chiave in (
        ("connection-graph", "generatedAt"),
        ("connection-point", "at"),
        ("connection-tick", "at"),
    ):
        assert SCHEMA["$defs"][nome]["properties"][chiave]["pattern"] == ISO.pattern
    for nome in ("connection-node", "connection-detail"):
        scelte = SCHEMA["$defs"][nome]["properties"]["lastContact"]["anyOf"]
        assert scelte[1]["pattern"] == ISO.pattern


def test_errore_di_data_senza_il_valore():
    with pytest.raises(ContractValidationError) as preso:
        nodo(last_contact="token sk-finto")
    assert "sk-finto" not in str(preso.value)
