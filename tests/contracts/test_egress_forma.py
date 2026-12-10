"""Il filtro d'uscita toglie i segreti, non la forma del lavoro (PG0b-2b, revisione).

`egress.outbound` toglie i segreti letterali, i valori dei file sensibili e le
credenziali riconoscibili (`Bearer ...`, `X-Hub-Token: ...`). Hash, SHA di git,
date, percorsi ed email escono come sono: la redazione dei dati personali resta
facoltativa (`redazione_pii`). Trasporti finti, nessuna rete.
"""

import hashlib
import json
import re
from types import SimpleNamespace

import pytest

from ryzhuk_os import channels, completion, connectors, egress, events, files, guardrails, providers
from ryzhuk_os.mission import Mission
from tests.contracts.test_egress_contract import MARCATORI, StoreFinto, radice  # noqa: F401
from tests.contracts.test_egress_uscite_vere import (  # noqa: F401
    CHIAVE_PROVIDER,
    _ArchivioTelegram,
    aperture,
    ganci,
    posta,
)

SHA256 = hashlib.sha256(b"contenuto finto").hexdigest()
SHA_GIT = "3f786850e387550fdab836ed7e6dc881de23001b"
DATA = "2026-12-09"
PERCORSO = "specs/2026-12-09-x.md"
EMAIL = "mario@example.com"
NUMERO = "123456789012"
BEARER_VALORE = "abcDEF123456" * 4
HUB_VALORE = "tokenfintodelgancio123"
INTATTI = (SHA256, SHA_GIT, DATA, PERCORSO, EMAIL, NUMERO)
TOLTI = (MARCATORI["vault"], MARCATORI[".env"], BEARER_VALORE, HUB_VALORE)
TESTO = " ".join(
    INTATTI
    + (MARCATORI["vault"], MARCATORI[".env"], "Bearer " + BEARER_VALORE)
    + ("X-Hub-Token: " + HUB_VALORE,)
)


def _verifica(testo: str) -> None:
    for valore in INTATTI:
        assert valore in testo, valore
    for valore in TOLTI:
        assert valore not in testo, valore
    assert "Bearer RIMOSSO" in testo
    assert "X-Hub-Token: RIMOSSO" in testo


def test_credenziali_tolte_senza_toccare_hash_date_ed_email():
    testo = f"Bearer {BEARER_VALORE} X-Hub-Token: {HUB_VALORE}"
    assert guardrails.redact_credentials(testo) == "Bearer RIMOSSO X-Hub-Token: RIMOSSO"


@pytest.mark.parametrize("innocuo", ["a1" * 20, "b2" * 32, SHA_GIT, SHA256, DATA, EMAIL, NUMERO])
def test_esadecimale_senza_prefisso_resta(innocuo):
    assert guardrails.redact_credentials(innocuo) == innocuo
    assert guardrails.redact_credentials(f"commit {innocuo} fatto") == f"commit {innocuo} fatto"


def test_redact_completa_resta_per_la_redazione_pii():
    assert guardrails.redact(EMAIL) == "indirizzo@rimosso"
    assert guardrails.redact(SHA256) == "TOKEN-RIMOSSO"
    assert guardrails.redact("Bearer " + BEARER_VALORE) == "Bearer RIMOSSO"


@pytest.mark.parametrize("vuoto", [None, ""])
def test_credenziali_valore_vuoto(vuoto):
    assert guardrails.redact_credentials(vuoto) == ""


def test_outbound_toglie_i_segreti_e_lascia_la_forma(radice):  # noqa: F811
    _verifica(egress.outbound(TESTO, "prova"))


def test_fim_toglie_i_segreti_e_lascia_la_forma(radice, posta):  # noqa: F811
    completion.fim_suggestions(
        {"provider": "deepseek"}, CHIAVE_PROVIDER, "prima " + TESTO, TESTO, store=None
    )
    _url, kwargs = posta[0]
    prompt = kwargs["json"]["prompt"]  # prima e dopo il cursore, nello stesso prompt
    _verifica(prompt)
    assert prompt.count(SHA_GIT) == 2 and prompt.count("Bearer RIMOSSO") == 2


def test_prompt_del_provider_toglie_i_segreti_e_lascia_la_forma(radice, aperture):  # noqa: F811
    agent = {"kind": "api", "provider": "openai", "model": "finto"}
    messaggi = [{"role": "user", "content": TESTO}]
    with pytest.raises(providers.ProviderError):
        providers.run(agent, CHIAVE_PROVIDER, "sistema " + TESTO, messaggi, lambda *_a: None)
    _url, payload, _headers = aperture[0]
    for messaggio in payload["messages"]:
        _verifica(messaggio["content"])


def test_gancio_toglie_i_segreti_e_lascia_ora_e_id(radice, ganci):  # noqa: F811
    quando = "2026-12-10T09:00:00+01:00"
    ident = "a1b2c3d4" * 4
    corpo = {"testo": TESTO, "quando": quando, "id": ident}
    events._send({"url": "https://example.invalid/h"}, json.dumps(corpo).encode("utf-8"))
    inviato = json.loads(ganci[0][1])
    _verifica(inviato["testo"])
    assert inviato["quando"] == quando and inviato["id"] == ident


def test_argomenti_mcp_con_data_percorso_ed_email_restano(radice, posta):  # noqa: F811
    argomenti = {"percorso": PERCORSO, "data": DATA, "email": EMAIL, "rev": SHA_GIT}
    c = connectors.HttpConnector("srv", "http://127.0.0.1:9/mcp")
    c._request("tools/call", {"name": "leggi", "arguments": argomenti})
    inviato = json.loads(posta[0][1]["content"])
    assert inviato["params"]["arguments"] == argomenti


class _Permessi:
    def setting(self, key):
        return "on" if key == "cap.codice" else None


def _missione(root):
    missione = object.__new__(Mission)
    missione.store = _Permessi()
    missione.hub = SimpleNamespace(_project_root=lambda: root)
    missione.boss = {"id": "agente-1", "params": {}}
    missione.work_order_id = "lavoro-1"
    missione.id = "missione-finta"
    missione.running = True
    missione.waiting = ""
    missione.audit_entries = []
    missione.note = missione.audit_entries.append
    return missione


def test_sha_di_leggi_file_arriva_al_modello_e_serve_a_scrivi_file(radice, aperture, tmp_path):  # noqa: F811
    lavoro = tmp_path / "lavoro"
    lavoro.mkdir()
    (lavoro / "a.py").write_bytes(b"prima\n")
    missione = _missione(lavoro)
    letto = missione._read_file({"percorso": "a.py"})
    sha = files.read(lavoro, "a.py")["sha256"]
    assert sha in letto
    agent = {"kind": "api", "provider": "openai", "model": "finto"}
    with pytest.raises(providers.ProviderError):
        providers.run(
            agent, CHIAVE_PROVIDER, "", [{"role": "user", "content": letto}], lambda *_a: None
        )
    visto = re.search(r"sha256: ([0-9a-f]{64})", json.dumps(aperture[0][1])).group(1)
    assert visto == sha
    esito = missione._write_file({"percorso": "a.py", "testo": "dopo\n", "sha256_atteso": visto})
    assert esito.startswith("ok:"), esito
    assert (lavoro / "a.py").read_text() == "dopo\n"


def test_telegram_taglia_dopo_il_filtro(radice, posta, monkeypatch):  # noqa: F811
    bot = channels.Telegram(_ArchivioTelegram(), hub=None)
    risposta = "x" * 3990 + MARCATORI["vault"]
    monkeypatch.setattr(bot, "_reply", lambda _t: risposta)
    bot._handle({"message": {"chat": {"id": 5}, "text": "ciao"}})
    inviato = posta[0][1]["json"]["text"]
    assert len(inviato) <= 4000
    assert MARCATORI["vault"][:10] not in inviato


def test_chiavi_json_composte_nei_file_sensibili(tmp_path):
    root = tmp_path / "progetto"
    root.mkdir()
    (root / "credentials.json").write_text(
        json.dumps({"mysecretvalue": "valore-uno-finto-123", "dbpasswordprod": "valore-due-456"}),
        encoding="utf-8",
    )
    egress.configure(store=StoreFinto(), roots=lambda: [root], data_dir=tmp_path / "d")
    try:
        out = egress.outbound("a valore-uno-finto-123 b valore-due-456 c", "prova")
    finally:
        egress.configure()
    assert "valore-uno-finto-123" not in out and "valore-due-456" not in out
    assert not egress.is_sensitive_name("mysecretvalue")  # l'elenco del hub non cambia


def test_la_suite_non_guarda_il_repo_ne_la_sua_data():
    """La fixture di `tests/conftest.py` isola il filtro: niente radici, `data/` finta."""
    assert egress._radici() == ()
    assert egress._store is None
    assert egress._data_dir != egress.PLANCIA / "data"


def test_radici_che_falliscono_fermano_l_invio(tmp_path):
    def guasta():
        raise OSError("progetto finto irraggiungibile")

    egress.configure(store=StoreFinto(), roots=guasta, data_dir=tmp_path / "d")
    try:
        with pytest.raises(egress.EgressError):
            egress.outbound("testo", "prova")
        with pytest.raises(egress.EgressError):
            egress.secrets()
    finally:
        egress.configure()


IBAN = "IT60X0542811101000000123456"


@pytest.fixture
def archivio_pii(tmp_path):
    from ryzhuk_os.store import Store

    store = Store(tmp_path / "hub.sqlite3")
    egress.configure(store=store, roots=lambda: [], data_dir=tmp_path / "d")
    yield store
    egress.configure()


def test_redazione_pii_spenta_email_e_iban_intatti(archivio_pii):
    testo = f"scrivi a {EMAIL}, iban {IBAN}, hash {SHA256}"
    assert egress.outbound(testo, "prova") == testo
    archivio_pii.set_setting("redazione_pii", False)
    assert egress.outbound(testo, "prova") == testo


def test_redazione_pii_accesa_maschera_email_e_iban(archivio_pii):
    archivio_pii.set_setting("redazione_pii", True)
    out = egress.outbound(f"scrivi a {EMAIL}, iban {IBAN} Bearer {BEARER_VALORE}", "prova")
    assert EMAIL not in out and IBAN not in out and BEARER_VALORE not in out
    assert "indirizzo@rimosso" in out and "IBAN-RIMOSSO" in out and "Bearer RIMOSSO" in out
    archivio_pii.delete_setting("redazione_pii")
    assert EMAIL in egress.outbound(f"scrivi a {EMAIL}", "prova")


def test_redazione_pii_illeggibile_ferma_l_invio(tmp_path):
    class Guasto(StoreFinto):
        def setting(self, key):
            if key == "redazione_pii":
                raise OSError("archivio finto illeggibile")
            return super().setting(key)

    egress.configure(store=Guasto(), roots=lambda: [], data_dir=tmp_path / "d")
    try:
        with pytest.raises(egress.EgressError):
            egress.outbound("testo", "prova")
    finally:
        egress.configure()


def test_bearer_minuscolo_tolto():
    assert guardrails.redact_credentials(f"bearer {BEARER_VALORE}") == "Bearer RIMOSSO"
    assert guardrails.redact_credentials(f"BEARER {BEARER_VALORE} ok") == "Bearer RIMOSSO ok"


def test_bearer_base64_tolto_per_intero():
    token = "abc+DEF/ghi123+456/xyz=="
    assert guardrails.redact_credentials(f"Bearer {token}") == "Bearer RIMOSSO"
    esce = guardrails.redact_credentials(f"auth: Bearer {token}, fine")
    assert esce == "auth: Bearer RIMOSSO, fine"
