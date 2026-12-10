"""Con `redazione_pii` accesa gli hash escono interi (PG0c-1).

Gli esadecimali lunghi (32-64 caratteri, almeno una lettera) sono hash, SHA di
git e id: non sono dati personali. `egress.outbound` li lascia passare anche
quando la redazione dei dati personali e' accesa, cosi' lo sha256 di
`leggi_file` torna intero a `scrivi_file`. I segreti esadecimali noti e le
credenziali dalla forma restano tolti; email, numeri, carte e IBAN restano
mascherati. `guardrails.redact` (log, trascrizioni, pannelli) non cambia.
Trasporti finti, nessuna rete.
"""

import hashlib
import json
import re

import pytest

from ryzhuk_os import egress, files, guardrails, providers
from tests.contracts.test_egress_contract import StoreFinto
from tests.contracts.test_egress_forma import _missione
from tests.contracts.test_egress_uscite_vere import CHIAVE_PROVIDER, aperture  # noqa: F401

CONTENUTO = b"prima 13\n"  # il suo sha256 contiene 15 cifre di fila
SHA256 = hashlib.sha256(CONTENUTO).hexdigest()
SHA_GIT = "8859fb74cda18d81399845342613565ecbfc4d34"  # 17 cifre di fila
SHA_MAIUSCOLO = SHA256.upper()
ID_CHIAMATA = "a1b2c3d4" * 4
SEGRETO_VAULT = "0f1e2d3c4b5a69788796a5b4c3d2e1f0aa"
SEGRETO_ENV = "9d8c7b6a5f4e3d2c1b0a99887766554433221100"
BEARER_HEX = "deadbeef0123456789abcdef01234567"
HUB_HEX = "cafebabe9876543210fedcba98765432"
EMAIL = "mario@example.com"
TELEFONO = "+39 333 1234567"
CARTA = "4111 1111 1111 1111"
IBAN = "IT60X0542811101000000123456"
SOLE_CIFRE = "1234567890" * 4


class StorePii(StoreFinto):
    def __init__(self):
        super().__init__()
        self._impostazioni["redazione_pii"] = True

    def credential_secrets(self):
        return {"cred-finta": SEGRETO_VAULT}


@pytest.fixture
def pii(tmp_path):
    root = tmp_path / "progetto"
    root.mkdir()
    (root / ".env").write_text("CHIAVE=%s\n" % SEGRETO_ENV, encoding="utf-8")
    store = StorePii()
    egress.configure(store=store, roots=lambda: [root], data_dir=tmp_path / "d")
    assert egress.redazione_pii() is True
    yield root
    egress.configure()


def test_premessa_l_hash_contiene_una_fila_di_cifre():
    assert re.search(r"\d{10,}", SHA256) and re.search(r"\d{10,}", SHA_GIT)
    assert guardrails.redact(SHA256) == "TOKEN-RIMOSSO"  # la redazione completa non cambia


@pytest.mark.parametrize("hash_", [SHA256, SHA_GIT, SHA_MAIUSCOLO, ID_CHIAMATA])
def test_hash_escono_interi(pii, hash_):
    testo = f"hash {hash_}, json {json.dumps({'sha256': hash_})} url /blob/{hash_}/a.py."
    assert egress.outbound(testo, "prova") == testo


def test_segreti_esadecimali_noti_restano_tolti(pii):
    out = egress.outbound(f"v {SEGRETO_VAULT} e {SEGRETO_ENV} fine", "prova")
    assert SEGRETO_VAULT not in out and SEGRETO_ENV not in out
    assert out == f"v {egress.RISERVATO} e {egress.RISERVATO} fine"


def test_credenziali_esadecimali_restano_tolte(pii):
    out = egress.outbound(f"Bearer {BEARER_HEX} e X-Hub-Token: {HUB_HEX}", "prova")
    assert BEARER_HEX not in out and HUB_HEX not in out
    assert out == "Bearer RIMOSSO e X-Hub-Token: RIMOSSO"


def test_dati_personali_restano_mascherati(pii):
    testo = f"{EMAIL} tel {TELEFONO} carta {CARTA} iban {IBAN} cifre {SOLE_CIFRE} hash {SHA256}"
    out = egress.outbound(testo, "prova")
    for valore in (EMAIL, TELEFONO, CARTA, IBAN, SOLE_CIFRE):
        assert valore not in out, valore
    for maschera in ("indirizzo@rimosso", "NUMERO-RIMOSSO", "CARTA-RIMOSSA", "IBAN-RIMOSSO"):
        assert maschera in out, maschera
    assert SHA256 in out


def test_hash_dentro_un_email_resta_mascherato(pii):
    for email in (f"{SHA256}@example.com", f"mario@{ID_CHIAMATA}.example.com"):
        out = egress.outbound(f"scrivi a {email} ora", "prova")
        assert out == "scrivi a indirizzo@rimosso ora", out


def test_numero_attaccato_a_un_hash_non_esce(pii):
    out = egress.outbound(f"tel {TELEFONO} {SHA256}", "prova")
    assert TELEFONO not in out and "1234567" not in out
    assert out.endswith(SHA256)


TOKEN_IGNOTO = "7e3f9a1c5b2d8e4f6a0c1b3d5e7f9a2c"


@pytest.mark.parametrize(
    "modello",
    [
        'api_key = "{}"',
        "api_key={}",
        "AUTH_TOKEN: {}",
        '{{"apiKey": "{}"}}',
        "https://example.invalid/x?token={}&a=1",
        "secret: '{}'",
        "password={}",
        "pwd = {}",
        "auth={}",
        "client-secret : {}",
        "API_KEY={}",
    ],
)
def test_esadecimale_dopo_un_nome_di_credenziale_resta_mascherato(pii, modello):
    testo = modello.format(TOKEN_IGNOTO)
    out = egress.outbound(testo, "prova")
    assert TOKEN_IGNOTO not in out, out
    assert out == modello.format("TOKEN-RIMOSSO")
    assert TOKEN_IGNOTO not in guardrails.redact_personal(testo.upper())


@pytest.mark.parametrize(
    "modello",
    [
        "sha256: {}",
        '{{"sha256_atteso": "{}"}}',
        "sha256={}",
        "commit {}",
        "ok: contenuto di token.py (sha256: {}):",
        "ok: contenuto di auth_keys.txt (sha256: {}):",
        "la chiave di cache e' {}",
    ],
)
def test_hash_con_nomi_innocui_esce_intero(pii, modello):
    for hash_ in (SHA256, SHA_GIT):
        testo = modello.format(hash_)
        assert egress.outbound(testo, "prova") == testo


def test_risultato_vero_di_leggi_file_esce_intero(pii, tmp_path):
    lavoro = tmp_path / "lavoro"
    lavoro.mkdir()
    (lavoro / "token.py").write_bytes(CONTENUTO)
    letto = _missione(lavoro)._read_file({"percorso": "token.py"})
    assert SHA256 in letto
    assert SHA256 in egress.outbound(letto, "prova")


@pytest.mark.parametrize("vuoto", [None, ""])
def test_valore_vuoto(vuoto):
    assert guardrails.redact_personal(vuoto) == ""


def test_flusso_leggi_scrivi_con_redazione_pii_accesa(pii, aperture, tmp_path):  # noqa: F811
    lavoro = tmp_path / "lavoro"
    lavoro.mkdir()
    (lavoro / "a.py").write_bytes(CONTENUTO)
    missione = _missione(lavoro)
    letto = missione._read_file({"percorso": "a.py"})
    sha = files.read(lavoro, "a.py")["sha256"]
    assert sha == SHA256 and sha in letto
    agent = {"kind": "api", "provider": "openai", "model": "finto"}
    with pytest.raises(providers.ProviderError):
        providers.run(
            agent, CHIAVE_PROVIDER, "", [{"role": "user", "content": letto}], lambda *_a: None
        )
    visto = re.search(r"sha256: ([0-9a-f]{64})", json.dumps(aperture[0][1]))
    assert visto, "lo sha256 non e' arrivato intero al modello"
    esito = missione._write_file(
        {"percorso": "a.py", "testo": "dopo\n", "sha256_atteso": visto.group(1)}
    )
    assert esito.startswith("ok:"), esito
    assert (lavoro / "a.py").read_text() == "dopo\n"
