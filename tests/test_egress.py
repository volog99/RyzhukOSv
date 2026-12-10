"""Filtro d'uscita `egress.outbound` (spec progetti 7.4, tappa PG0b-1).

Solo dati finti in cartelle temporanee: mai `data/` vera, nessuna rete.
"""

import base64
import logging

import pytest

from ryzhuk_os import egress

ENV = "MARCATORE-ENV-qwertyuiop"
PEM_RIGA = "MIIBOgIBAAJBAKj34GkxFhD90vcNLYLInFEXmarcatorePEMxyz"
RSA_RIGA = "b3BlbnNzaC1rZXktdjEAAAAAmarcatoreRSAuvw"
JSON_SEGRETO = "MARCATORE-JSON-asdfghjkl"
TOKEN = "MARCATORE-TOKEN-zxcvbnm"
PEER = "MARCATORE-PEER-poiuytre"
FERNET = "FERNETfinto_ABCDEFGHIJKLMNOPQRSTUVWXYZabcd="
REGISTRO = "MARCATORE-REGISTRO-lkjhgfds"
REGISTRO_SIGILLATO = "plain:" + base64.b64encode(REGISTRO.encode()).decode()
VAULT = "sk-ant-MARCATORE-VAULT-mnbvcxz"
SMTP = "MARCATORE-SMTP-plokijuh"
TELEGRAM = "123456:MARCATORE-TELEGRAM-ygvtfc"
EMBEDDING = "sk-MARCATORE-EMBEDDING-rdxesz"


class StoreFinto:
    """Le due letture che il filtro fa sull'archivio, con valori finti."""

    def __init__(self, segreti=None, impostazioni=None):
        self.segreti = segreti or {}
        self.impostazioni = impostazioni or {}

    def credential_secrets(self):
        return dict(self.segreti)

    def setting(self, key):
        return self.impostazioni.get(key)


def _scrivi(path, testo):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(testo, encoding="utf-8")


@pytest.fixture
def ambiente(tmp_path):
    radice = tmp_path / "progetto"
    plancia = tmp_path / "plancia"
    data = plancia / "data"
    _scrivi(radice / ".env", f"API_KEY={ENV}\nDEBUG=1\n")
    _scrivi(
        radice / "certs" / "server.pem",
        f"-----BEGIN PRIVATE KEY-----\n{PEM_RIGA}\n-----END PRIVATE KEY-----\n",
    )
    _scrivi(plancia / ".ssh" / "id_rsa", f"-----BEGIN OPENSSH PRIVATE KEY-----\n{RSA_RIGA}\n")
    _scrivi(radice / "credentials.json", '{"client_secret": "%s", "n": 3}' % JSON_SEGRETO)
    _scrivi(radice / ".env.example", "API_KEY=valore-di-esempio-123\n")
    _scrivi(radice / "id_utils.py", 'VALORE = "valore-di-codice-456"\n')
    _scrivi(radice / "credentials.py", 'NOME = "credenziale-del-codice-789"\n')
    _scrivi(data / "token.txt", TOKEN + "\n")
    _scrivi(data / "assistant_peer_token.txt", PEER)
    _scrivi(data / "fernet.key", FERNET)
    _scrivi(data / "registro.key", REGISTRO_SIGILLATO)
    store = StoreFinto(
        {"cred-1": VAULT, "vuota": "", "nulla": None},
        {
            "smtp_password": SMTP,
            "telegram_token": TELEGRAM,
            "embedding_key": EMBEDDING,
            "pushover_token": None,
            "avvisi_webhook": "",
        },
    )
    egress.configure(store=store, roots=lambda: [radice, plancia, None, ""], data_dir=data)
    yield radice
    egress.configure()


TUTTI = (ENV, PEM_RIGA, RSA_RIGA, JSON_SEGRETO, TOKEN, PEER, FERNET, REGISTRO)
TUTTI += (REGISTRO_SIGILLATO, VAULT, SMTP, TELEGRAM, EMBEDDING)


def test_nessun_marcatore_esce(ambiente):
    testo = "inizio " + " | ".join(TUTTI) + " fine"
    out = egress.outbound(testo, "prova")
    for valore in TUTTI:
        assert valore not in out
    assert out.startswith("inizio [riservato]")
    assert out.endswith("fine")


@pytest.mark.parametrize("vuoto", [None, ""])
def test_testo_vuoto_o_none(ambiente, vuoto):
    assert egress.outbound(vuoto, "prova") == ""


def test_destinazione_vuota_non_rompe(ambiente):
    assert egress.outbound(f"x {ENV}", "") == "x [riservato]"
    assert egress.outbound(f"x {ENV}", None) == "x [riservato]"


def test_file_non_sensibili_restano(ambiente):
    testo = "valore-di-esempio-123 valore-di-codice-456 credenziale-del-codice-789"
    assert egress.outbound(testo, "prova") == testo


def test_valori_corti_dei_file_restano(ambiente):
    assert egress.outbound("DEBUG=1 e API_KEY", "prova") == "DEBUG=1 e API_KEY"


def test_letterali_piu_corti_della_soglia_restano(tmp_path):
    data = tmp_path / "data"
    egress.configure(
        store=StoreFinto({"c": "abc"}, {"smtp_password": "12345"}),
        roots=lambda: [],
        data_dir=data,
    )
    try:
        assert egress.outbound("abc 12345 abcdef", "prova") == "abc 12345 abcdef"
    finally:
        egress.configure()


def test_valore_piu_lungo_tolto_intero(tmp_path):
    egress.configure(
        store=StoreFinto({"a": "segreto-corto", "b": "segreto-corto-ma-lungo"}),
        roots=lambda: [],
        data_dir=tmp_path,
    )
    try:
        assert egress.outbound("x segreto-corto-ma-lungo y", "p") == "x [riservato] y"
    finally:
        egress.configure()


def test_impostazioni_non_testuali(tmp_path):
    egress.configure(
        store=StoreFinto(impostazioni={"avvisi_webhook": {"url": "https://h/MARCATOREhook"}}),
        roots=lambda: [],
        data_dir=tmp_path,
    )
    try:
        assert "MARCATOREhook" not in egress.outbound("https://h/MARCATOREhook", "p")
        egress.configure(
            store=StoreFinto(impostazioni={"smtp_password": 12345678}),
            roots=lambda: [],
            data_dir=tmp_path,
        )
        assert egress.outbound("abc", "p") == "abc"
    finally:
        egress.configure()


def test_credenziali_dopo_i_segreti_e_dati_personali_intatti(ambiente):
    """Solo le credenziali riconoscibili; email e date sono di `redazione_pii`."""
    out = egress.outbound("Bearer abcdefghijklmnop a mario@example.com il 2026-12-10", "prova")
    assert out == "Bearer RIMOSSO a mario@example.com il 2026-12-10"


def test_annota_destinazione_e_byte_mai_il_valore(ambiente, caplog):
    with caplog.at_level(logging.INFO, logger="ryzhuk_os.egress"):
        egress.outbound(f"chiave {VAULT}", "telegram")
    testo = caplog.text
    assert "telegram" in testo
    assert str(len(VAULT.encode())) in testo
    assert VAULT not in testo


def test_idempotente(ambiente):
    testo = f"a {ENV} b mario@example.com {TOKEN}"
    una = egress.outbound(testo, "p")
    assert egress.outbound(una, "p") == una


def test_senza_archivio_filtra_i_file(tmp_path):
    _scrivi(tmp_path / "r" / ".env", f"K={ENV}\n")
    egress.configure(store=None, roots=lambda: [tmp_path / "r"], data_dir=tmp_path / "nessuna")
    try:
        assert egress.outbound(ENV, "p") == "[riservato]"
    finally:
        egress.configure()


def test_file_nuovo_visto_dopo_refresh(tmp_path):
    radice = tmp_path / "r"
    radice.mkdir()
    egress.configure(store=None, roots=lambda: [radice], data_dir=tmp_path / "d")
    try:
        assert egress.outbound(ENV, "p") == ENV
        _scrivi(radice / ".env", f"K={ENV}\n")
        egress.refresh()
        assert egress.outbound(ENV, "p") == "[riservato]"
    finally:
        egress.configure()


def test_archivio_rotto_blocca_l_uscita(tmp_path):
    class Rotto(StoreFinto):
        def credential_secrets(self):
            raise OSError("disco")

    egress.configure(store=Rotto(), roots=lambda: [], data_dir=tmp_path)
    try:
        with pytest.raises(egress.EgressError) as err:
            egress.outbound("testo", "p")
        assert "OSError" not in str(err.value)
    finally:
        egress.configure()


def test_cartelle_nascoste_e_dati_saltati(tmp_path):
    radice = tmp_path / "r"
    _scrivi(radice / "node_modules" / "pkg" / ".env", f"K={ENV}\n")
    egress.configure(store=None, roots=lambda: [radice], data_dir=tmp_path / "d")
    try:
        assert egress.outbound(ENV, "p") == ENV
    finally:
        egress.configure()


def test_cartella_data_del_progetto_filtrata(tmp_path):
    radice = tmp_path / "progetto"
    _scrivi(radice / "sub" / "data" / ".env", f"K={ENV}\n")
    egress.configure(store=None, roots=lambda: [radice], data_dir=tmp_path / "plancia" / "data")
    try:
        assert egress.outbound(ENV, "p") == RISERVATO
    finally:
        egress.configure()


def test_cartella_data_della_plancia_non_riletta(tmp_path):
    data = tmp_path / "plancia" / "data"
    _scrivi(data / "chiave.pem", f"-----BEGIN PRIVATE KEY-----\n{PEM_RIGA}\n")
    egress.configure(store=None, roots=lambda: [tmp_path / "plancia"], data_dir=data)
    try:
        assert egress.outbound(PEM_RIGA, "p") == PEM_RIGA
    finally:
        egress.configure()


RISERVATO = "[riservato]"
HOOK = "https://hooks.example.com/services/T000/AbCdEfGhIjKlMnOpQrStUv"
VISIBILI = (
    "configuration",
    "Database",
    "production",
    "localhost",
    "postgres",
    "service_account",
    "https://api.example.com/v1/items",
    "https://accounts.google.com/o/oauth2/auth",
    "example.com",
)


def test_commenti_e_valori_comuni_restano(tmp_path):
    radice = tmp_path / "progetto"
    _scrivi(
        radice / ".env",
        "# Database configuration\nDB_HOST=localhost\nAPP_ENV=production\n"
        "export DB_ENGINE=postgres\nDB_PASSWORD=Segreto-Vero-123\n"
        f"API_URL=https://api.example.com/v1/items\nHOOK={HOOK}\n",
    )
    _scrivi(
        radice / "credentials.json",
        '{\n "type": "service_account",\n'
        ' "auth_uri": "https://accounts.google.com/o/oauth2/auth",\n'
        f' "client_secret": "{JSON_SEGRETO}"\n}}\n',
    )
    _scrivi(radice / ".netrc", "machine example.com login mario password Netrc-Segreto-99\n")
    _scrivi(radice / ".git-credentials", "https://mario:Git-Segreto-4567@example.com\n")
    egress.configure(store=None, roots=lambda: [radice], data_dir=tmp_path / "d")
    try:
        visibile = " ".join(VISIBILI)
        assert egress.outbound(visibile, "p") == visibile
        for segreto in ("Segreto-Vero-123", HOOK, JSON_SEGRETO, "Netrc-Segreto-99"):
            assert egress.outbound(f"a {segreto} b", "p") == f"a {RISERVATO} b", segreto
        assert "Git-Segreto-4567" not in egress.outbound("Git-Segreto-4567", "p")
    finally:
        egress.configure()


CHIAVE_UNO = "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVphYmNkZWY="
CHIAVE_DUE = "c2VncmV0by1kaS1wcm92YS1maW50by0xMjM0NQ=="


def test_chiavi_base64_con_padding_tolte(tmp_path):
    radice = tmp_path / "progetto"
    _scrivi(radice / "segreto.key", f"{CHIAVE_UNO}\n{CHIAVE_DUE}\n")
    _scrivi(radice / ".env", f"# commento\n{CHIAVE_DUE[:-2]}x==\nVUOTA=\n")
    egress.configure(store=None, roots=lambda: [radice], data_dir=tmp_path / "d")
    try:
        for chiave in (CHIAVE_UNO, CHIAVE_DUE, CHIAVE_DUE[:-2] + "x=="):
            assert egress.outbound(f"a {chiave} b", "p") == f"a {RISERVATO} b", chiave
        assert egress.outbound("VUOTA= resta", "p") == "VUOTA= resta"
    finally:
        egress.configure()


def test_registro_rotto_blocca_l_uscita(tmp_path):
    _scrivi(tmp_path / "registro.key", "plain:%%%non-base64")
    egress.configure(store=StoreFinto(), roots=lambda: [], data_dir=tmp_path)
    try:
        with pytest.raises(egress.EgressError) as err:
            egress.outbound("testo", "p")
        assert "Error" not in str(err.value)
    finally:
        egress.configure()


def test_senza_archivio_un_solo_avviso(tmp_path, caplog):
    egress.configure(store=None, roots=lambda: [], data_dir=tmp_path)
    try:
        with caplog.at_level(logging.WARNING, logger="ryzhuk_os.egress"):
            egress.outbound("uno", "p")
            egress.outbound("due", "p")
        avvisi = [r for r in caplog.records if "senza archivio" in r.getMessage()]
        assert len(avvisi) == 1
    finally:
        egress.configure()


def test_valori_letterali_in_cache(ambiente, monkeypatch):
    from ryzhuk_os import store

    chiamate = []
    vero = store.unseal

    def conta(valore):
        chiamate.append(valore)
        return vero(valore)

    monkeypatch.setattr(store, "unseal", conta)
    egress.refresh()
    egress.outbound("uno", "p")
    egress.outbound("due", "p")
    assert len(chiamate) == 1
    egress.refresh()
    egress.outbound("tre", "p")
    assert len(chiamate) == 2
