"""Con `redazione_pii` accesa esce intero solo il digest sha256 etichettato (PG0c-1).

Lista permessa: un digest di esattamente 64 caratteri esadecimali subito dopo
un'etichetta sha256 (`sha256`, `sha256_atteso`, `sha-256`) con `:` o `=`,
virgolette facoltative (anche con barra), solo spazi o tab nel separatore.
Cosi' lo sha256 di `leggi_file` torna intero a `scrivi_file`. Tutto il resto
(SHA di git, esadecimali nudi, valori di dict senza etichetta) resta mascherato
come prima; `guardrails.redact` non cambia. Trasporti finti, nessuna rete.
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
TOKEN_IGNOTO = "7e3f9a1c5b2d8e4f6a0c1b3d5e7f9a2c"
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
    egress.configure(store=StorePii(), roots=lambda: [root], data_dir=tmp_path / "d")
    assert egress.redazione_pii() is True
    yield root
    egress.configure()


def _esce(testo: str) -> str:
    return egress.outbound(testo, "prova")


def test_premessa_il_digest_contiene_una_fila_di_cifre():
    assert re.search(r"\d{15}", SHA256) and re.search(r"\d{10,}", SHA_GIT)
    assert guardrails.redact(SHA256) == "TOKEN-RIMOSSO"  # la redazione completa non cambia


@pytest.mark.parametrize(
    "modello",
    [
        "ok: contenuto di a.py (sha256: {}):\nprima 13",  # leggi_file
        "ok: contenuto di token.py (sha256: {}):",
        "file aggiornato: a.py sha256={} tx=t-1",  # ricevuta di scrivi_file
        '{{"azione": "scrivi_file", "sha256_atteso": "{}"}}',
        '{{\\"azione\\": \\"scrivi_file\\", \\"sha256_atteso\\": \\"{}\\"}}',
        "sha-256: {}",
        "SHA256 = '{}'",
        'sha256:\t"{}"',
    ],
)
def test_digest_etichettato_esce_intero(pii, modello):
    for digest in (SHA256, SHA256.upper()):
        testo = modello.format(digest)
        assert _esce(testo) == testo


@pytest.mark.parametrize(
    "modello",
    [
        "{}",
        "commit {}",
        "sha1: {}",
        "sha256 {}",  # senza `:` o `=`
        "sha256:\n{}",  # mai a capo nel separatore
        "sha256:= {}",
        "cache_key: {}",
        "mysha256: {}",
        "x_sha256={}",
        "api_key={}",
        'API_KEY="{}"',
        'API_KEY=\\"{}\\"',
        "api_key:={}",
        "https://example.invalid/x?token={}&a=1",
    ],
)
@pytest.mark.parametrize("valore", [SHA256, SHA_GIT, TOKEN_IGNOTO])
def test_esadecimale_senza_etichetta_mascherato_come_prima(pii, modello, valore):
    testo = modello.format(valore)
    out = _esce(testo)
    assert valore not in out, out
    assert out == guardrails.redact(testo)


def test_digest_di_lunghezza_diversa_mascherato(pii):
    for valore in (SHA256[:63], SHA256 + "a", SHA_GIT):
        assert valore not in _esce(f"sha256: {valore}")


def test_valori_di_dict_senza_etichetta_mascherati(pii):
    dati = {"api_key": TOKEN_IGNOTO, "sha256_atteso": SHA256, "rev": SHA_GIT}
    out = egress.map_strings(dati, _esce)
    assert out == {k: "TOKEN-RIMOSSO" for k in dati}


def test_segreti_esadecimali_noti_restano_tolti(pii):
    out = _esce(f"v {SEGRETO_VAULT} e {SEGRETO_ENV} fine")
    assert out == f"v {egress.RISERVATO} e {egress.RISERVATO} fine"


def test_credenziali_esadecimali_restano_tolte(pii):
    out = _esce(f"Bearer {BEARER_HEX} e X-Hub-Token: {HUB_HEX}")
    assert out == "Bearer RIMOSSO e X-Hub-Token: RIMOSSO"


def test_dati_personali_restano_mascherati(pii):
    testo = f"{EMAIL} tel {TELEFONO} carta {CARTA} iban {IBAN} cifre {SOLE_CIFRE} sha256: {SHA256}"
    out = _esce(testo)
    for valore in (EMAIL, TELEFONO, CARTA, IBAN, SOLE_CIFRE):
        assert valore not in out, valore
    for maschera in ("indirizzo@rimosso", "NUMERO-RIMOSSO", "CARTA-RIMOSSA", "IBAN-RIMOSSO"):
        assert maschera in out, maschera
    assert out.endswith("sha256: " + SHA256)


def test_digest_dentro_un_email_mascherato(pii):
    assert _esce(f"a sha256: {SHA256}@example.com ora") == "a sha256: indirizzo@rimosso ora"


def test_numero_prima_del_digest_mascherato(pii):
    out = _esce(f"tel {TELEFONO} sha256: {SHA256}")
    assert out == f"tel NUMERO-RIMOSSO sha256: {SHA256}"


@pytest.mark.parametrize("vuoto", [None, ""])
def test_valore_vuoto(vuoto):
    assert guardrails.redact_personal(vuoto) == ""


def test_azione_json_con_sha256_atteso_resta_valida(pii):
    azione = {"azione": "scrivi_file", "percorso": "a.py", "testo": "x", "sha256_atteso": SHA256}
    assert json.loads(_esce(json.dumps(azione)))["sha256_atteso"] == SHA256


def test_flusso_leggi_scrivi_con_redazione_pii_accesa(pii, aperture, tmp_path):  # noqa: F811
    lavoro = tmp_path / "lavoro"
    lavoro.mkdir()
    (lavoro / "a.py").write_bytes(CONTENUTO)
    missione = _missione(lavoro)
    letto = missione._read_file({"percorso": "a.py"})
    assert files.read(lavoro, "a.py")["sha256"] == SHA256 and SHA256 in letto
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


def test_due_scritture_di_fila_senza_rileggere(pii, tmp_path):
    lavoro = tmp_path / "lavoro"
    lavoro.mkdir()
    (lavoro / "a.py").write_bytes(CONTENUTO)
    missione = _missione(lavoro)
    prima = missione._write_file({"percorso": "a.py", "testo": "uno\n", "sha256_atteso": SHA256})
    assert prima.startswith("ok:"), prima
    visto = re.search(r"sha256: ([0-9a-fA-F]{64})\)", _esce(prima))
    assert visto, "il digest della scrittura non e' uscito intero"
    assert visto.group(1) == hashlib.sha256(b"uno\n").hexdigest()
    seconda = missione._write_file(
        {"percorso": "a.py", "testo": "due\n", "sha256_atteso": visto.group(1)}
    )
    assert seconda.startswith("ok:"), seconda
    assert (lavoro / "a.py").read_text() == "due\n"
