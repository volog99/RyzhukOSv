"""Criterio 28 sulle uscite vere (tappa PG0b-2b).

Per provider, completamento, embedding, connettori, canale Telegram, avvisi e
ganci: un segreto finto messo nell'archivio o in un file sensibile finto non
arriva al trasporto. Il trasporto e' sempre finto (monkeypatch): nessuna rete.
Le credenziali dovute al destinatario (chiave del provider, token Pushover,
password SMTP, firma del gancio) restano: il filtro tocca il contenuto.
Se il filtro non puo' leggere l'archivio, al trasporto non arriva niente.
"""

import json
import types

import httpx
import pytest

from ryzhuk_os import (
    alerts,
    channels,
    completion,
    connectors,
    cost_governor,
    egress,
    embeddings,
    events,
    local_model_profile,
    providers,
)
from tests.contracts.test_egress_contract import MARCATORI, radice  # noqa: F401

SEGRETI = " ".join(MARCATORI.values())
TESTO = "ciao " + SEGRETI + " fine"
CHIAVE_PROVIDER = "sk-chiave-del-destinatario-finta"
ID_CHIAMATA = "call_" + "a1" * 16  # 32 cifre esadecimali: un id, non un segreto


def _pulito(registrato) -> None:
    testo = registrato if isinstance(registrato, str) else json.dumps(registrato)
    for nome, valore in MARCATORI.items():
        assert valore not in testo, nome
    assert "ciao" in testo and "fine" in testo


class _Fermo(Exception):
    """Il trasporto finto ha registrato: la chiamata si ferma qui."""


class _Risposta:
    def __init__(self, data=None, text=""):
        self.status_code = 200
        self._data = data if data is not None else {}
        self.text = text or json.dumps(self._data)

    def raise_for_status(self):
        return None

    def json(self):
        return self._data


class _Misura:
    def __init__(self, *_a, **_k):
        self.usage = {}

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


class _FiloSubito:
    """`threading.Thread` che esegue subito: gli avvisi diventano sincroni."""

    def __init__(self, target=None, daemon=None, **_k):
        self._target = target

    def start(self):
        self._target()


class _ArchivioRotto:
    def credential_secrets(self):
        raise OSError("disco finto illeggibile")

    def setting(self, _key):
        return None


@pytest.fixture
def rotto(tmp_path):
    egress.configure(store=_ArchivioRotto(), roots=lambda: [], data_dir=tmp_path / "d")
    yield
    egress.configure()


@pytest.fixture
def aperture(monkeypatch):
    """`providers._open` finto: registra url, corpo e intestazioni, poi si ferma."""
    registro = []

    def finto(url, payload, headers):
        registro.append((url, payload, headers))
        raise providers.ProviderError("trasporto finto")

    monkeypatch.setattr(providers, "_open", finto)
    return registro


def _messaggi():
    return [
        {
            "role": "user",
            "content": [
                {"text": TESTO},
                {"image": {"mime": "image/png", "data": "aW1tYWdpbmU=", "name": "a.png"}},
            ],
        },
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": ID_CHIAMATA,
                    "type": "function",
                    "function": {"name": "leggi", "arguments": json.dumps({"q": TESTO})},
                }
            ],
        },
        {"role": "tool", "tool_call_id": ID_CHIAMATA, "name": "leggi", "content": TESTO},
    ]


@pytest.mark.parametrize("provider", ["anthropic", "openai", "ollama"])
def test_provider_api(radice, aperture, provider):  # noqa: F811
    agent = {"kind": "api", "provider": provider, "model": "finto"}
    with pytest.raises(providers.ProviderError):
        providers.run(agent, CHIAVE_PROVIDER, "sistema " + TESTO, _messaggi(), lambda *_a: None)
    url, payload, headers = aperture[0]
    _pulito(payload)
    corpo = json.dumps(payload)
    if provider != "ollama":
        assert CHIAVE_PROVIDER in json.dumps(headers)  # la chiave del destinatario resta
    if provider == "openai":
        assert ID_CHIAMATA in corpo  # l'id della chiamata non diventa TOKEN-RIMOSSO
        chiamata = next(m for m in payload["messages"] if m.get("tool_calls"))["tool_calls"][0]
        assert json.loads(chiamata["function"]["arguments"])["q"].startswith("ciao ")
    if provider == "anthropic":
        assert "aW1tYWdpbmU=" in corpo  # l'immagine resta com'era


def test_provider_terminale(radice, monkeypatch):  # noqa: F811
    visti = []
    monkeypatch.setattr(
        providers,
        "_terminal",
        lambda agent, secret, system, messages, *a: visti.append((system, messages)) or {},
    )
    providers.run({"kind": "terminal"}, "", "sistema " + TESTO, _messaggi(), lambda *_a: None)
    _pulito(visti[0])


def test_provider_messaggi_originali_intatti(radice, aperture):  # noqa: F811
    messaggi = _messaggi()
    with pytest.raises(providers.ProviderError):
        providers.run({"provider": "openai"}, CHIAVE_PROVIDER, "", messaggi, lambda *_a: None)
    assert messaggi[2]["content"] == TESTO  # lo storico non si tocca: si filtra la copia


def test_provider_archivio_rotto_non_parte(rotto, aperture):
    with pytest.raises(providers.ProviderError):
        providers.run({"provider": "openai"}, CHIAVE_PROVIDER, "s", _messaggi(), lambda *_a: None)
    assert aperture == []


def test_prova_rapida_ollama(radice, aperture, monkeypatch):  # noqa: F811
    monkeypatch.setattr(local_model_profile, "get_profile", lambda *_a: {"ollama_tag": "m"})
    monkeypatch.setattr(
        local_model_profile, "ollama_payload_fields", lambda *_a, **_k: {"options": {}}
    )
    with pytest.raises(providers.ProviderError):
        providers.ollama_quick_test("p", TESTO)
    _pulito(aperture[0][1])


@pytest.fixture
def posta(monkeypatch):
    """`httpx.post` finto per tutti i moduli: registra e risponde vuoto."""
    registro = []

    def finto(url, **kwargs):
        registro.append((url, kwargs))
        return _Risposta({"choices": [{"text": "x"}], "data": [], "result": {}})

    monkeypatch.setattr(httpx, "post", finto)
    monkeypatch.setattr(cost_governor, "Metered", _Misura)
    monkeypatch.setattr(alerts, "threading", types.SimpleNamespace(Thread=_FiloSubito))
    return registro


def test_completamento_fim(radice, posta):  # noqa: F811
    completion.fim_suggestions(
        {"provider": "deepseek"}, CHIAVE_PROVIDER, "prima " + TESTO, TESTO + " dopo", store=None
    )
    url, kwargs = posta[0]
    _pulito(kwargs["json"])
    assert kwargs["headers"]["Authorization"] == "Bearer " + CHIAVE_PROVIDER


def test_embedding_openai_e_ollama(radice, posta):  # noqa: F811
    embeddings.openai_embedder(CHIAVE_PROVIDER, store=None)(TESTO)
    embeddings.ollama_embedder()(TESTO)
    assert len(posta) == 2
    for _url, kwargs in posta:
        _pulito(kwargs["json"])
    assert posta[0][1]["headers"]["Authorization"] == "Bearer " + CHIAVE_PROVIDER


class _Ingresso:
    def __init__(self):
        self.scritto = []

    def write(self, testo):
        self.scritto.append(testo)

    def flush(self):
        return None


class _Processo:
    def __init__(self):
        self.stdin = _Ingresso()

    def poll(self):
        return None


def _richiesta():
    return {
        "jsonrpc": "2.0",
        "id": 7,
        "method": "tools/call",
        "params": {
            "name": "cerca",
            "arguments": {"q": TESTO},
            "protocolVersion": "2025-06-18",
        },
    }


def test_connettore_locale(radice):  # noqa: F811
    c = connectors.Connector("srv", "finto")
    c.process = _Processo()
    c._send(_richiesta())
    inviato = json.loads(c.process.stdin.scritto[0])
    _pulito(inviato)
    assert inviato["id"] == 7 and inviato["method"] == "tools/call"
    assert inviato["params"]["protocolVersion"] == "2025-06-18"  # il protocollo resta


def test_connettore_locale_archivio_rotto(rotto):
    c = connectors.Connector("srv", "finto")
    c.process = _Processo()
    with pytest.raises(connectors.ConnectorError):
        c._send(_richiesta())
    assert c.process.stdin.scritto == []


def test_connettore_http(radice, posta):  # noqa: F811
    c = connectors.HttpConnector("srv", "http://127.0.0.1:9/mcp")
    c._request("tools/call", _richiesta()["params"])
    inviato = json.loads(posta[0][1]["content"])
    _pulito(inviato)
    assert inviato["params"]["protocolVersion"] == "2025-06-18"
    assert inviato["params"]["_meta"]  # i metadati del protocollo restano


def test_connettore_http_archivio_rotto(rotto, posta):
    c = connectors.HttpConnector("srv", "http://127.0.0.1:9/mcp")
    with pytest.raises(connectors.ConnectorError):
        c._request("tools/call", {"arguments": {"q": "x"}})
    assert posta == []


class _ArchivioTelegram:
    def setting(self, key):
        return {"telegram_token": "123:token-del-bot-finto"}.get(key, "")


def test_canale_telegram(radice, posta):  # noqa: F811
    bot = channels.Telegram(_ArchivioTelegram(), hub=None)
    bot._call("sendMessage", {"chat_id": 123456789012, "text": TESTO})
    url, kwargs = posta[0]
    _pulito(kwargs["json"])
    assert kwargs["json"]["chat_id"] == 123456789012
    assert "token-del-bot-finto" in url  # l'indirizzo del bot resta


def test_canale_telegram_archivio_rotto(rotto, posta):
    bot = channels.Telegram(_ArchivioTelegram(), hub=None)
    assert bot._call("sendMessage", {"chat_id": 1, "text": "x"}) == {}
    assert posta == []


class _Smtp:
    inviati: list = []
    accessi: list = []

    def __init__(self, *_a, **_k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def starttls(self):
        return None

    def login(self, user, password):
        _Smtp.accessi.append((user, password))

    def send_message(self, msg):
        _Smtp.inviati.append(msg)


def test_avvisi(radice, posta, monkeypatch):  # noqa: F811
    import smtplib

    _Smtp.inviati, _Smtp.accessi = [], []
    monkeypatch.setattr(smtplib, "SMTP", _Smtp)
    avviso = {"tipo": "prova " + TESTO, "testo": TESTO}
    alerts._webhook("http://127.0.0.1:9/gancio", avviso)
    alerts._ntfy("argomento", avviso)
    alerts._pushover("utente-finto:token-pushover-finto", avviso)
    smtp = {"to": "a@b.it", "host": "h", "user": "u", "password": "pw-smtp-dovuta"}
    alerts._email(smtp, avviso)
    assert len(posta) == 3
    _pulito(posta[0][1]["json"])
    _pulito(posta[1][1]["json"])
    _pulito(posta[2][1]["data"])
    assert posta[2][1]["data"]["token"] == "token-pushover-finto"
    assert posta[2][1]["data"]["user"] == "utente-finto"
    assert avviso["testo"] == TESTO  # l'avviso mostrato in pagina non cambia
    msg = _Smtp.inviati[0]
    _pulito(str(msg["Subject"]) + " " + msg.get_content())
    assert _Smtp.accessi == [("u", "pw-smtp-dovuta")]


def test_avvisi_archivio_rotto(rotto, posta, monkeypatch):
    import smtplib

    _Smtp.inviati = []
    monkeypatch.setattr(smtplib, "SMTP", _Smtp)
    avviso = {"tipo": "t", "testo": "x"}
    alerts._webhook("http://127.0.0.1:9/gancio", avviso)
    alerts._ntfy("argomento", avviso)
    alerts._pushover("u:t", avviso)
    alerts._email({"to": "a@b.it", "host": "h"}, avviso)
    assert posta == [] and _Smtp.inviati == []


@pytest.fixture
def ganci(monkeypatch):
    registro = []

    def finto(url, content=b"", headers=None, **_k):
        registro.append((url, content, headers or {}))

    monkeypatch.setattr(events.safe_http, "post", finto)
    return registro


def test_gancio_firmato_sul_corpo_filtrato(radice, ganci):  # noqa: F811
    hook = {"url": "https://example.invalid/h", "secret": "segreto-del-gancio"}
    events._send(hook, json.dumps({"testo": TESTO, "n": 3}).encode("utf-8"))
    _url, corpo, headers = ganci[0]
    _pulito(corpo.decode("utf-8"))
    assert json.loads(corpo)["n"] == 3
    assert headers["X-Hub-Signature"] == events.signature("segreto-del-gancio", corpo)


def test_gancio_testo_non_json(radice, ganci):  # noqa: F811
    events._send({"url": "https://example.invalid/h"}, TESTO.encode("utf-8"))
    _pulito(ganci[0][1].decode("utf-8"))


def test_gancio_archivio_rotto(rotto, ganci):
    events._send({"url": "https://example.invalid/h"}, b'{"testo": "x"}')
    assert ganci == []


def test_valori_vuoti_non_rompono(radice, posta, ganci, aperture):  # noqa: F811
    events._send({"url": "https://example.invalid/h"}, b"")
    alerts._webhook("http://127.0.0.1:9/gancio", {})
    channels.Telegram(_ArchivioTelegram(), hub=None)._call("getUpdates", {})
    c = connectors.Connector("srv", "finto")
    c.process = _Processo()
    c._send({"jsonrpc": "2.0", "id": 1, "method": "ping"})
    with pytest.raises(providers.ProviderError):
        providers.run({"provider": "openai"}, CHIAVE_PROVIDER, "", [], lambda *_a: None)
    assert ganci and posta and c.process.stdin.scritto and aperture
