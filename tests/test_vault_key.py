"""Test della chiave di riserva del vault del bundle (ADR-095 punto 3, T-010-OS)."""

from __future__ import annotations

import base64

import pytest

from ryzhuk_os import vault_key


def _xor(data: bytes, pad: bytes) -> bytes:
    return bytes(b ^ pad[i % len(pad)] for i, b in enumerate(data))


def _fake_dpapi_factory():
    """Un doppio di DPAPI iniettabile: XOR con un padding fisso (cosi' il
    testo in chiaro non compare mai nel blob, come una vera cifratura) piu'
    un prefisso di controllo, cosi' su Linux si esercita lo stesso ramo di
    codice che su Windows userebbe `crypt32.CryptProtectData`. `None` per
    `unprotect=True` su un blob che non porta il prefisso simula un
    profilo Windows diverso da quello che ha sigillato il dato."""
    marker = b"WIN-USER-A:"
    pad = b"\x9cQ\x1f\xe2\x7f\x03\xb5\x44"

    def fake(data: bytes, unprotect: bool):
        if unprotect:
            plain = _xor(data, pad)
            if not plain.startswith(marker):
                return None
            return plain[len(marker) :]
        return _xor(marker + data, pad)

    return fake


def test_ensure_vault_key_genera_e_rilegge_senza_dpapi(tmp_path):
    """Senza DPAPI (ripiego esplicito): la chiave viene generata, scritta con
    permessi 0600 fuori dalla posizione data e riletta identica."""
    key_path = tmp_path / "outside_data" / "vault_key.bin"
    no_dpapi = lambda data, unprotect: None  # noqa: E731

    key1 = vault_key.ensure_vault_key(key_path=key_path, dpapi_func=no_dpapi)
    assert key_path.exists()
    raw = key_path.read_bytes()
    assert raw.startswith(b"raw:")
    assert key1 in raw  # ripiego esplicito: dichiarato "raw", non un DPAPI che finge

    key2 = vault_key.ensure_vault_key(key_path=key_path, dpapi_func=no_dpapi)
    assert key1 == key2


def test_ensure_vault_key_su_dpapi_il_file_non_contiene_la_chiave_in_chiaro(tmp_path):
    """Con DPAPI disponibile (vero doppio iniettato): il file su disco non
    contiene mai la chiave grezza - ne' come sottostringa in chiaro."""
    key_path = tmp_path / "vault_key.bin"
    fake_dpapi = _fake_dpapi_factory()

    key = vault_key.ensure_vault_key(key_path=key_path, dpapi_func=fake_dpapi)
    raw_on_disk = key_path.read_bytes()
    assert raw_on_disk.startswith(b"dpapi:")
    assert key not in raw_on_disk

    reread = vault_key.ensure_vault_key(key_path=key_path, dpapi_func=fake_dpapi)
    assert reread == key


def test_migrazione_da_vecchia_posizione_conserva_la_chiave_e_rimuove_la_vecchia(tmp_path):
    """Vault «vecchio»: la chiave sta in chiaro nella vecchia posizione
    (dentro quella che sarebbe `data/`). La migrazione la sposta protetta
    fuori da li' e rimuove la vecchia copia SOLO dopo averla riletta."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    legacy_path = data_dir / "fernet.key"
    old_key = b"a" * 44
    legacy_path.write_bytes(old_key)

    new_path = tmp_path / "outside_data" / "vault_key.bin"
    fake_dpapi = _fake_dpapi_factory()

    migrated = vault_key.ensure_vault_key(
        key_path=new_path, legacy_path=legacy_path, dpapi_func=fake_dpapi
    )
    assert migrated == old_key
    assert not legacy_path.exists()  # rimossa solo ora, dopo la rilettura riuscita
    assert new_path.exists()
    assert old_key not in new_path.read_bytes()  # mai in chiaro nella nuova posizione (DPAPI)


def test_migrazione_non_verificata_lascia_intatta_la_vecchia_copia(tmp_path, monkeypatch):
    """Se la rilettura dopo la scrittura non tornasse la stessa chiave, la
    vecchia copia NON viene rimossa e l'errore e' esplicito."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    legacy_path = data_dir / "fernet.key"
    legacy_path.write_bytes(b"b" * 44)
    new_path = tmp_path / "outside_data" / "vault_key.bin"

    calls = {"n": 0}
    no_dpapi = lambda data, unprotect: None  # noqa: E731

    real_read = vault_key._read_key_file

    def flaky_read(path, *, dpapi_func):
        calls["n"] += 1
        if calls["n"] == 1:
            return b"corrotta-non-la-stessa-chiave"
        return real_read(path, dpapi_func=dpapi_func)

    monkeypatch.setattr(vault_key, "_read_key_file", flaky_read)

    with pytest.raises(vault_key.VaultKeyError):
        vault_key.ensure_vault_key(key_path=new_path, legacy_path=legacy_path, dpapi_func=no_dpapi)

    assert legacy_path.exists()  # mai rimossa: la verifica e' fallita


def test_unseal_con_dato_corrotto_da_errore_esplicito(tmp_path):
    """Un errore di decifratura non torna mai una stringa vuota che verrebbe
    scambiata per «nessun segreto»: solleva `VaultKeyError`."""
    key_path = tmp_path / "vault_key.bin"
    no_dpapi = lambda data, unprotect: None  # noqa: E731

    sealed = vault_key.seal("segreto-vero", key_path=key_path, dpapi_func=no_dpapi)
    corrupted = sealed[:-4] + "AAAA"

    with pytest.raises(vault_key.VaultKeyError):
        vault_key.unseal(corrupted, key_path=key_path, dpapi_func=no_dpapi)


def test_unseal_dpapi_profilo_diverso_da_errore_esplicito():
    """Un blob DPAPI sigillato per un altro utente Windows non decifra: la
    funzione lo segnala, non finge un vault vuoto."""
    fake_dpapi = _fake_dpapi_factory()
    other_user_blob = "dpapi:" + base64.b64encode(b"\x07WIN-USER-B:qualcosa").decode("ascii")

    with pytest.raises(vault_key.VaultKeyError):
        vault_key.unseal(other_user_blob, dpapi_func=fake_dpapi)


def test_seal_unseal_round_trip_con_dpapi():
    fake_dpapi = _fake_dpapi_factory()
    sealed = vault_key.seal("chiave-privata-pem", dpapi_func=fake_dpapi)
    assert sealed.startswith("dpapi:")
    assert vault_key.unseal(sealed, dpapi_func=fake_dpapi) == "chiave-privata-pem"


def test_protection_label_riflette_dpapi_o_ripiego():
    assert vault_key.protection_label(dpapi_func=lambda d, u: None) != "DPAPI di Windows"
    assert vault_key.protection_label(dpapi_func=_fake_dpapi_factory()) == "DPAPI di Windows"


def test_default_key_path_fuori_da_data(tmp_path, monkeypatch):
    """La posizione di default non e' mai dentro una cartella `data/`."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(vault_key.sys, "platform", "linux")
    path = vault_key.default_key_path()
    assert "data" not in path.parts
