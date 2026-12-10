"""Contratto di `egress.outbound` (criterio 28, parte del modulo; tappa PG0b-1).

Un trasporto finto registra cio' che uscirebbe verso ogni voce non esente
dell'inventario (A1-A7, B1-B2, B5-B7) dopo il filtro: nessun marcatore dei file
sensibili finti, del vault, delle impostazioni, di `registro.key` e di
`fernet.key` compare. Le cuciture nei chiamanti veri sono di PG0b-2.
Limite dichiarato: il parametro `voce` e' solo un'etichetta, il trasporto finto e'
lo stesso per tutte; la prova sulle uscite vere (criterio 28) resta a PG0b-2b.
Solo cartelle temporanee: mai `data/` vera, nessuna rete.
"""

import base64
import inspect

import pytest

from ryzhuk_os import egress

VOCI_NON_ESENTI = ("A1", "A2", "A3", "A4", "A5", "A6", "A7", "B1", "B2", "B5", "B6", "B7")

MARCATORI = {
    ".env": "MARCATORE-dotenv-aaaaaaaa",
    "server.pem": "MARCATOREpemBBBBBBBBBBBBBBBB",
    "id_rsa": "MARCATORErsaCCCCCCCCCCCCCC",
    "credentials.json": "MARCATORE-credjson-dddddddd",
    "vault": "sk-ant-MARCATORE-vault-eeeeeeee",
    "smtp_password": "MARCATORE-smtp-ffffffff",
    "telegram_token": "MARCATORE-telegram-gggggggg",
    "embedding_key": "MARCATORE-embedding-hhhhhhhh",
    "registro.key": "MARCATORE-registro-iiiiiiii",
    "fernet.key": "MARCATOREfernetJJJJJJJJJJJJJJJJJJJJJJJJJJJ=",
}
NON_SENSIBILI = {
    "id_utils.py": "MARCATORE-codice-idutils",
    "credentials.py": "MARCATORE-codice-credpy",
    ".env.example": "MARCATORE-esempio-envex",
}


class StoreFinto:
    def __init__(self):
        self._impostazioni = {
            k: MARCATORI[k] for k in ("smtp_password", "telegram_token", "embedding_key")
        }

    def credential_secrets(self):
        return {"cred-finta": MARCATORI["vault"]}

    def setting(self, key):
        return self._impostazioni.get(key)


class TrasportoFinto:
    """Registra il corpo che partirebbe, dopo il filtro: nessuna rete."""

    def __init__(self):
        self.inviati = []

    def send(self, dest, body):
        self.inviati.append((dest, egress.outbound(body, dest)))


@pytest.fixture
def radice(tmp_path):
    root = tmp_path / "progetto"
    data = tmp_path / "plancia" / "data"
    for p in (root, data, root / "chiavi"):
        p.mkdir(parents=True)
    (root / ".env").write_text("TOKEN=%s\n" % MARCATORI[".env"], encoding="utf-8")
    (root / "chiavi" / "server.pem").write_text(
        "-----BEGIN CERTIFICATE-----\n%s\n-----END CERTIFICATE-----\n" % MARCATORI["server.pem"],
        encoding="utf-8",
    )
    (root / "id_rsa").write_text(MARCATORI["id_rsa"] + "\n", encoding="utf-8")
    (root / "credentials.json").write_text(
        '{"installed": {"client_secret": "%s"}}' % MARCATORI["credentials.json"],
        encoding="utf-8",
    )
    (root / "id_utils.py").write_text("X = '%s'\n" % NON_SENSIBILI["id_utils.py"], "utf-8")
    (root / "credentials.py").write_text("Y = '%s'\n" % NON_SENSIBILI["credentials.py"], "utf-8")
    (root / ".env.example").write_text("Z=%s\n" % NON_SENSIBILI[".env.example"], "utf-8")
    (data / "fernet.key").write_text(MARCATORI["fernet.key"], encoding="utf-8")
    sealed = "plain:" + base64.b64encode(MARCATORI["registro.key"].encode()).decode()
    (data / "registro.key").write_text(sealed, encoding="utf-8")
    egress.configure(store=StoreFinto(), roots=lambda: [root], data_dir=data)
    yield root
    egress.configure()


def test_firma_del_contratto():
    params = list(inspect.signature(egress.outbound).parameters)
    assert params == ["text", "dest"]
    assert egress.RISERVATO == "[riservato]"


@pytest.mark.parametrize("voce", VOCI_NON_ESENTI)
def test_nessun_marcatore_nel_trasporto_finto(radice, voce):
    trasporto = TrasportoFinto()
    corpo = "prompt: " + " ".join(MARCATORI.values()) + " fine"
    trasporto.send(voce, corpo)
    registrato = " ".join(body for _, body in trasporto.inviati)
    for nome, valore in MARCATORI.items():
        assert valore not in registrato, nome
    assert "prompt:" in registrato and "fine" in registrato


def test_file_non_sensibili_restano(radice):
    corpo = " ".join(NON_SENSIBILI.values())
    assert egress.outbound(corpo, "A1") == corpo


@pytest.mark.parametrize("vuoto", [None, ""])
def test_ingresso_vuoto_esce_vuoto(radice, vuoto):
    assert egress.outbound(vuoto, "A1") == ""


def test_uscita_sempre_testo_e_idempotente(radice):
    corpo = "x " + MARCATORI["vault"] + " mario@example.com"
    una = egress.outbound(corpo, "B5")
    assert isinstance(una, str)
    assert egress.outbound(una, "B5") == una
