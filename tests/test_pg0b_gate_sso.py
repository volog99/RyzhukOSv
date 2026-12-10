"""PG0b-2a: il dettaglio del gate dei connettori (B1) e lo scambio SSO (B13).

Spec `docs/superpowers/specs/2026-12-09-progetti-design.md`, sezione 7.4.
Tutto finto: nessun server MCP, nessuna rete, nessun token.
"""

from __future__ import annotations

import pytest

from ryzhuk_os import connectors, permissions, sso
from ryzhuk_os import gate as gates
from ryzhuk_os import hub as hub_mod
from ryzhuk_os.hub import Hub
from ryzhuk_os.store import Store

# -- B1: argomenti nel dettaglio del gate dei connettori ---------------------


class FakeConnector:
    def __init__(self):
        self.calls: list = []

    def call(self, tool, arguments):
        self.calls.append((tool, arguments))
        return {"text": "fatto", "truncated": False, "failed": False}


@pytest.fixture
def equipped(tmp_path, monkeypatch):
    store = Store(tmp_path / "hub.sqlite3")
    hub = Hub(store, lambda _event: None)
    store.add_server("files", "comando-finto")
    fake = FakeConnector()
    monkeypatch.setattr(connectors, "get", lambda _row: fake)
    monkeypatch.setattr(hub, "connectors_of", lambda _agent: [("files", [{"name": "saluta"}])])
    agent = store.add_agent(name="Dora", params={"connettori": ["files"]})
    asked: list = []

    def ask(_agent, key, detail, alert_detail=None):
        asked.append((key, detail))
        return True

    monkeypatch.setattr(hub.gate, "ask", ask)
    return hub, agent, fake, asked


def _call(hub, agent, arguments):
    call = {"connettore": "files", "strumento": "saluta"}
    if arguments is not ...:
        call["argomenti"] = arguments
    return hub.use_tools(agent, [call])


def test_connettori_il_dettaglio_mostra_gli_argomenti_redatti_e_troncati(equipped):
    hub, agent, fake, asked = equipped
    hub.store.set_setting("cap.connettori", permissions.ASK)
    long_value = "x" * 5000
    report = _call(hub, agent, {"email": "mario.rossi@example.com", "testo": long_value})
    assert "[ok]" in report
    ((key, detail),) = asked
    assert key == "connettori"
    assert detail.startswith("files/saluta")
    assert "mario.rossi@example.com" not in detail
    assert "indirizzo@rimosso" in detail
    assert long_value not in detail
    assert len(detail) <= len("files/saluta") + hub_mod.TOOL_ARGS_MAX + 60
    assert "troncat" in detail
    # Lo strumento riceve gli argomenti veri: cambia solo cio' che vede il capo.
    assert fake.calls == [("saluta", {"email": "mario.rossi@example.com", "testo": long_value})]


def test_connettori_il_dettaglio_redatto_finisce_anche_nel_registro(equipped):
    hub, agent, _fake, _asked = equipped
    hub.store.set_setting("cap.connettori", permissions.ON)
    _call(hub, agent, {"email": "mario.rossi@example.com"})
    detail = hub.store.audit(kind="connettori")[0]["detail"]
    assert "mario.rossi@example.com" not in detail
    assert "files/saluta" in detail


@pytest.mark.parametrize("arguments", [..., None, {}, [], "testo libero"])
def test_connettori_argomenti_vuoti_o_assenti(equipped, arguments):
    hub, agent, fake, asked = equipped
    hub.store.set_setting("cap.connettori", permissions.ASK)
    report = _call(hub, agent, arguments)
    assert "[ok]" in report
    ((_key, detail),) = asked
    assert detail.startswith("files/saluta")
    assert "nessun argomento" in detail
    assert fake.calls == [("saluta", {})]


def test_connettori_l_ok_resta_per_lo_strumento(equipped):
    """`permessiDettaglio` per strumento vince ancora: il sottotasto e' il nome."""
    hub, _agent, fake, asked = equipped
    hub.store.set_setting("cap.connettori", permissions.ASK)
    agent = hub.store.add_agent(
        name="Eva",
        params={"connettori": ["files"], "permessiDettaglio": {"connettori:saluta": "off"}},
    )
    report = _call(hub, agent, {"nome": "Bruno"})
    assert "[RIFIUTATO]" in report
    assert asked == [] and fake.calls == []


def test_connettori_dettaglio_argomenti_funzione_pura():
    assert hub_mod.tool_call_detail("s", "t", {}) == "s/t (nessun argomento)"
    detail = hub_mod.tool_call_detail("s", "t", {"a": "b" * 1000})
    assert detail.endswith("[...argomenti troncati]")


def test_connettori_email_a_cavallo_del_taglio_e_redatta_prima(equipped):
    """Si redige prima di tagliare: nessun pezzo dell'email resta."""
    hub, agent, _fake, asked = equipped
    hub.store.set_setting("cap.connettori", permissions.ASK)
    email = "mario.rossi.lunghissimo@example.com"
    # `{"a": "` occupa 7 caratteri: l'email comincia a 290 e passa il 300.
    _call(hub, agent, {"a": "y " * 141 + " " + email + " coda" * 20})
    ((_key, detail),) = asked
    assert "troncat" in detail
    for piece in ("mario", "rossi", "lunghissimo", "@example", "example.com"):
        assert piece not in detail


SK = "sk-proj-ABCDEFGHIJKLMNOPQRSTUVWX0123456789"
GHP = "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef0123"


def test_connettori_chiavi_sensibili_riservate_anche_annidate(equipped):
    hub, agent, fake, asked = equipped
    hub.store.set_setting("cap.connettori", permissions.ASK)
    arguments = {
        "api_key": SK,
        "opzioni": {"token": GHP, "lista": [{"Password": "Pw-Segreta-99"}]},
        "Authorization": "Basic QUJDREVGRw==",
        "cookie": "sessione=abc",
        "nome": "Bruno",
    }
    _call(hub, agent, arguments)
    ((_key, detail),) = asked
    for value in (SK, GHP, "Pw-Segreta-99", "QUJDREVGRw", "sessione=abc"):
        assert value not in detail
    assert "[riservato]" in detail and "Bruno" in detail
    assert fake.calls == [("saluta", arguments)]


def _detail_of(hub, agent, asked, arguments):
    hub.store.set_setting("cap.connettori", permissions.ASK)
    asked.clear()
    _call(hub, agent, arguments)
    ((_key, detail),) = asked
    return detail


@pytest.mark.parametrize(
    "name",
    [
        "pwd",
        "api_key",
        "apiKey",
        "X-Auth-Token",
        "Authorization",
        "client.secret",
        "PIN",
        "jwt",
        # nomi composti senza separatori, anche in maiuscolo
        "accesstoken",
        "refreshtoken",
        "apitoken",
        "clientsecret",
        "secretkey",
        "privatekey",
        "accesskey",
        "xapikey",
        "newpassword",
        "oauth",
        "authentication",
        "setcookie",
        "ACCESSTOKEN",
        "CLIENTSECRET",
        "OAUTH",
        "user_accesstoken",
        # composti che finiscono in `key`
        "encryptionkey",
        "signingkey",
        "sshkey",
        "masterkey",
        "authkey",
        "licensekey",
    ],
)
def test_connettori_nomi_sensibili_per_parti(equipped, name):
    hub, agent, _fake, asked = equipped
    detail = _detail_of(hub, agent, asked, {name: "VALORE-MARCATORE"})
    assert "VALORE-MARCATORE" not in detail and "[riservato]" in detail


@pytest.mark.parametrize(
    "name", ["author", "keyword", "keyboard", "monkey", "turkey", "passaggio", "spinta"]
)
def test_connettori_nomi_innocui_non_mascherati(equipped, name):
    hub, agent, _fake, asked = equipped
    detail = _detail_of(hub, agent, asked, {name: "VALORE-MARCATORE"})
    assert "VALORE-MARCATORE" in detail and "[riservato]" not in detail


def test_connettori_segreto_custodito_con_spazi_in_coda(equipped):
    hub, agent, _fake, asked = equipped
    hub.store.add_credential("openai", "prova", "CHIAVE-CON-SPAZI-ABCDEFGH1234 \n")
    detail = _detail_of(hub, agent, asked, {"testo": "x CHIAVE-CON-SPAZI-ABCDEFGH1234 y"})
    assert "CHIAVE-CON-SPAZI" not in detail and "[riservato]" in detail


def test_connettori_valori_dell_ambiente_del_connettore_mascherati(equipped, monkeypatch):
    hub, agent, _fake, asked = equipped
    hub.store.add_server("conenv", "comando-finto", env={"X": "valore-lungo-123"})
    monkeypatch.setattr(hub, "connectors_of", lambda _agent: [("conenv", [{"name": "saluta"}])])
    hub.store.set_setting("cap.connettori", permissions.ASK)
    call = {"connettore": "conenv", "strumento": "saluta", "argomenti": {"q": "valore-lungo-123"}}
    hub.use_tools(agent, [call])
    ((_key, detail),) = asked
    assert detail.startswith("conenv/saluta")
    assert "valore-lungo-123" not in detail and "[riservato]" in detail


def test_connettori_argomenti_annidati_profondissimi(equipped):
    hub, agent, fake, asked = equipped
    deep: dict = {"fondo": "VALORE-MARCATORE"}
    for _ in range(2000):  # oltre il limite di ricorsione di Python
        deep = {"livello": deep}
    detail = _detail_of(hub, agent, asked, deep)
    assert "VALORE-MARCATORE" not in detail
    assert len(fake.calls) == 1
    # Prima del taglio: oltre MASK_DEPTH_MAX il resto e' [riservato].
    masked = hub_mod._mask_arguments(deep, ())
    level = 0
    while isinstance(masked, dict):
        masked = masked["livello"]
        level += 1
    assert masked == hub_mod.RESERVED
    assert level == hub_mod.MASK_DEPTH_MAX + 1


def test_connettori_annidamento_entro_il_limite_resta_visibile():
    shallow: dict = {"fondo": "VALORE-MARCATORE"}
    for _ in range(hub_mod.MASK_DEPTH_MAX):
        shallow = {"livello": shallow}
    assert "VALORE-MARCATORE" in str(hub_mod._mask_arguments(shallow, ()))


def test_connettori_valori_delle_chiavi_custodite_mascherati(equipped):
    hub, agent, _fake, asked = equipped
    hub.store.set_setting("cap.connettori", permissions.ASK)
    hub.store.add_credential("openai", "prova", "CHIAVE-CUSTODITA-ABCDEFGH1234")
    hub.store.add_credential("altro", "corta", "abc")
    _call(hub, agent, {"testo": "usa CHIAVE-CUSTODITA-ABCDEFGH1234 e abc"})
    ((_key, detail),) = asked
    assert "CHIAVE-CUSTODITA-ABCDEFGH1234" not in detail
    assert "[riservato]" in detail and "e abc" in detail


def test_connettori_l_avviso_esterno_riceve_solo_server_e_strumento(equipped, monkeypatch):
    hub, agent, _fake, _asked = equipped
    monkeypatch.undo()  # il gate vero, non quello finto della fixture
    monkeypatch.setattr(connectors, "get", lambda _row: FakeConnector())
    monkeypatch.setattr(hub, "connectors_of", lambda _agent: [("files", [{"name": "saluta"}])])
    hub.store.set_setting("cap.connettori", permissions.ASK)
    sent: list = []

    def notify(_publish, kind, text, *args, **extra):
        sent.append(text)
        hub.gate.answer(extra["requestId"], True)
        return {}

    monkeypatch.setattr(gates.alerts, "notify", notify)
    report = _call(hub, agent, {"nome": "Bruno", "email": "mario.rossi@example.com"})
    assert "[ok]" in report
    (text,) = sent
    assert text.endswith("files/saluta")
    assert "Bruno" not in text and "argomenti" not in text
    # Il capo, nella plancia e nel registro, vede invece gli argomenti redatti.
    assert "Bruno" in hub.store.audit(kind="connettori")[0]["detail"]


def test_gate_check_senza_alert_detail_non_cambia(tmp_path, monkeypatch):
    store = Store(tmp_path / "g.sqlite3")
    store.set_setting("cap.connettori", permissions.ASK)
    events: list = []
    gate = gates.Gate(store, events.append)
    sent: list = []

    def notify(_publish, kind, text, *args, **extra):
        sent.append(text)
        gate.answer(extra["requestId"], True)
        return {}

    monkeypatch.setattr(gates.alerts, "notify", notify)
    agent = store.add_agent(name="Dora")
    gate.check(agent, "connettori", "dettaglio pieno")
    gate.check(agent, "connettori", "dettaglio pieno", alert_detail="corto")
    assert sent[0].endswith("dettaglio pieno")
    assert sent[1].endswith("corto") and "dettaglio pieno" not in sent[1]
    needed = [e for e in events if e.get("kind") == "approvalNeeded"]
    assert [e["request"]["detail"] for e in needed] == ["dettaglio pieno", "dettaglio pieno"]


# -- B13: il segreto OAuth va solo all'host dell'issuer ----------------------


class Posted:
    def __init__(self):
        self.calls: list = []

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))

        class Response:
            def raise_for_status(self):
                return None

            def json(self):
                return {"id_token": "finto"}

        return Response()


@pytest.fixture
def posted(monkeypatch):
    spy = Posted()
    monkeypatch.setattr(sso.httpx, "post", spy)
    return spy


def _exchange(token_endpoint, issuer="https://login.example.com"):
    config = {"authorization_endpoint": issuer + "/auth", "token_endpoint": token_endpoint}
    return sso.exchange(config, "client1", "SEGRETO-FINTO", "codice", "http://x/cb", issuer=issuer)


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://evil.example.net/token",
        "https://login.example.com.evil.net/token",
        "https://evil.net/login.example.com/token",
        "https://login.example.com@evil.net/token",
        "https://login.example.com:8443/token",
        "http://login.example.com/token",
        "",
        "/token",
        "ftp://login.example.com/token",
    ],
)
def test_sso_token_endpoint_su_altro_host_nessuna_post(posted, endpoint):
    with pytest.raises(ValueError) as caught:
        _exchange(endpoint)
    assert posted.calls == []
    message = str(caught.value)
    assert "SEGRETO-FINTO" not in message
    assert "issuer" in message or "token" in message


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://login.example.com/token",
        "https://LOGIN.Example.COM/oauth/token",
        "https://login.example.com:443/token",
    ],
)
def test_sso_token_endpoint_sullo_stesso_host_passa(posted, endpoint):
    assert _exchange(endpoint) == {"id_token": "finto"}
    assert [url for url, _ in posted.calls] == [endpoint]


def test_sso_issuer_locale_in_http_con_porta(posted):
    issuer = "http://localhost:8080/realms/casa"
    assert _exchange("http://localhost:8080/realms/casa/token", issuer=issuer)
    with pytest.raises(ValueError):
        _exchange("http://localhost:9090/token", issuer=issuer)
    assert len(posted.calls) == 1


def test_sso_issuer_preso_dalla_configurazione(posted, monkeypatch):
    monkeypatch.setenv("RYZHUK_OS_OIDC_ISSUER", "https://login.example.com")
    monkeypatch.setenv("RYZHUK_OS_OIDC_CLIENT_ID", "client1")
    monkeypatch.setenv("RYZHUK_OS_OIDC_CLIENT_SECRET", "SEGRETO-FINTO")
    config = {"token_endpoint": "https://evil.example.net/token"}
    with pytest.raises(ValueError):
        sso.exchange(config, "client1", "SEGRETO-FINTO", "codice", "http://x/cb")
    assert posted.calls == []
    config = {"token_endpoint": "https://login.example.com/token"}
    assert sso.exchange(config, "client1", "SEGRETO-FINTO", "codice", "http://x/cb")
    assert len(posted.calls) == 1


@pytest.mark.parametrize("issuer", ["", "   ", None])
def test_sso_senza_issuer_nessuna_post(posted, monkeypatch, issuer):
    monkeypatch.delenv("RYZHUK_OS_OIDC_ISSUER", raising=False)
    config = {"token_endpoint": "https://login.example.com/token"}
    with pytest.raises(ValueError):
        sso.exchange(config, "c", "SEGRETO-FINTO", "codice", "http://x/cb", issuer=issuer)
    assert posted.calls == []


def test_sso_config_senza_token_endpoint(posted):
    with pytest.raises(ValueError):
        sso.exchange({}, "c", "s", "codice", "http://x/cb", issuer="https://login.example.com")
    assert posted.calls == []
