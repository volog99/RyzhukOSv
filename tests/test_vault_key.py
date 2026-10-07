"""Test della chiave di riserva del vault del bundle (ADR-095 punto 3, T-010-OS)."""

from __future__ import annotations

import base64
import sys

import pytest

from ryzhuk_os import vault_key


def _dpapi_locale():
    """Sul PC Windows la DPAPI vera (OS-3: senza DPAPI su Windows e' un errore);
    altrove il ripiego senza DPAPI, cioe' il ramo che Linux usa davvero."""
    if sys.platform.startswith("win"):
        return vault_key.dpapi
    return lambda data, unprotect: None


@pytest.fixture(autouse=True)
def _isolate_real_paths(tmp_path, monkeypatch):
    """OS-4: anche le prove che non passano `key_path` esplicito (es.
    `default_key_path`, `protection_label`) non devono mai risolvere dentro
    la cartella reale dell'utente."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))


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


@pytest.mark.skipif(
    sys.platform.startswith("win"),
    reason="ramo di ripiego senza DPAPI: su Windows DPAPI e' obbligatorio (OS-3, test_win32_*)",
)
def test_ensure_vault_key_genera_e_rilegge_senza_dpapi(tmp_path):
    """Senza DPAPI (ripiego esplicito): la chiave viene generata, scritta con
    permessi 0600 fuori dalla posizione data e riletta identica."""
    key_path = tmp_path / "outside_data" / "vault_key.bin"

    def no_dpapi(data, unprotect):
        return None  # noqa: E731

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


def test_migrazione_da_vecchia_posizione_conserva_la_chiave_e_non_la_cancella(tmp_path):
    """Vault «vecchio»: la chiave sta in chiaro nella vecchia posizione
    (dentro quella che sarebbe `data/`). La migrazione la COPIA protetta
    fuori da li' (OS-7: non distruttiva - la vecchia copia non viene mai
    cancellata da questo modulo, che non ha ne' l'autorita' ne' la certezza
    che nient'altro dipenda ancora da quel file)."""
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
    assert legacy_path.exists()  # OS-7: mai cancellata da questo modulo
    assert legacy_path.read_bytes() == old_key
    assert new_path.exists()
    # mai in chiaro nella nuova posizione (DPAPI)
    assert old_key not in new_path.read_bytes()

    # Una seconda chiamata rilegge la posizione nuova, non tocca piu' quella
    # vecchia.
    again = vault_key.ensure_vault_key(
        key_path=new_path, legacy_path=legacy_path, dpapi_func=fake_dpapi
    )
    assert again == old_key
    assert legacy_path.exists()


def test_migrazione_non_verificata_lascia_intatta_la_vecchia_copia(
    tmp_path, monkeypatch
):
    """Se la rilettura dopo la scrittura non tornasse la stessa chiave, la
    vecchia copia NON viene rimossa e l'errore e' esplicito."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    legacy_path = data_dir / "fernet.key"
    legacy_path.write_bytes(b"b" * 44)
    new_path = tmp_path / "outside_data" / "vault_key.bin"

    calls = {"n": 0}
    no_dpapi = _dpapi_locale()

    real_read = vault_key._read_key_file

    def flaky_read(path, *, dpapi_func):
        calls["n"] += 1
        if calls["n"] == 1:
            return b"corrotta-non-la-stessa-chiave"
        return real_read(path, dpapi_func=dpapi_func)

    monkeypatch.setattr(vault_key, "_read_key_file", flaky_read)

    with pytest.raises(vault_key.VaultKeyError):
        vault_key.ensure_vault_key(
            key_path=new_path, legacy_path=legacy_path, dpapi_func=no_dpapi
        )

    assert legacy_path.exists()  # mai rimossa: la verifica e' fallita


def test_unseal_con_dato_corrotto_da_errore_esplicito(tmp_path):
    """Un errore di decifratura non torna mai una stringa vuota che verrebbe
    scambiata per «nessun segreto»: solleva `VaultKeyError`."""
    key_path = tmp_path / "vault_key.bin"
    no_dpapi = _dpapi_locale()

    sealed = vault_key.seal("segreto-vero", key_path=key_path, dpapi_func=no_dpapi)
    corrupted = sealed[:-4] + "AAAA"

    with pytest.raises(vault_key.VaultKeyError):
        vault_key.unseal(corrupted, key_path=key_path, dpapi_func=no_dpapi)


def test_unseal_dpapi_profilo_diverso_da_errore_esplicito():
    """Un blob DPAPI sigillato per un altro utente Windows non decifra: la
    funzione lo segnala, non finge un vault vuoto."""
    fake_dpapi = _fake_dpapi_factory()
    other_user_blob = "dpapi:" + base64.b64encode(b"\x07WIN-USER-B:qualcosa").decode(
        "ascii"
    )

    with pytest.raises(vault_key.VaultKeyError):
        vault_key.unseal(other_user_blob, dpapi_func=fake_dpapi)


def test_seal_unseal_round_trip_con_dpapi():
    fake_dpapi = _fake_dpapi_factory()
    sealed = vault_key.seal("chiave-privata-pem", dpapi_func=fake_dpapi)
    assert sealed.startswith("dpapi:")
    assert vault_key.unseal(sealed, dpapi_func=fake_dpapi) == "chiave-privata-pem"


def test_protection_label_riflette_dpapi_o_ripiego():
    assert (
        vault_key.protection_label(dpapi_func=lambda d, u: None) != "DPAPI di Windows"
    )
    assert (
        vault_key.protection_label(dpapi_func=_fake_dpapi_factory())
        == "DPAPI di Windows"
    )


def test_default_key_path_fuori_da_data(tmp_path, monkeypatch):
    """La posizione di default non e' mai dentro una cartella `data/`."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(vault_key.sys, "platform", "linux")
    path = vault_key.default_key_path()
    assert "data" not in path.parts


# --------------------------------------------------------------- OS-1: corse


def test_ensure_vault_key_sotto_concorrenza_di_thread_nessun_vault_illeggibile(
    tmp_path,
):
    """2 thread x 200 prove: creano tutti la STESSA chiave la prima volta
    (nessun processo separato la crea in anticipo) e la rileggono - prima
    della correzione OS-1, 43/200 uscivano con un vault illeggibile."""
    import threading as _threading

    key_path = tmp_path / "vault_key.bin"
    no_dpapi = _dpapi_locale()
    errors: list[BaseException] = []
    keys: list[bytes] = []
    lock = _threading.Lock()

    def worker():
        try:
            key = vault_key.ensure_vault_key(key_path=key_path, dpapi_func=no_dpapi)
            with lock:
                keys.append(key)
        except BaseException as exc:  # noqa: BLE001 - vogliamo vedere anche i crash
            with lock:
                errors.append(exc)

    for _ in range(200):
        if key_path.exists():
            key_path.unlink()
        lock_file = key_path.with_name(key_path.name + ".lock")
        if lock_file.exists():
            lock_file.unlink()
        threads = [_threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    assert not errors, f"{
        len(errors)} prove hanno sollevato un errore: {
        errors[
            :3]}"
    # ogni giro produce UNA chiave condivisa fra i 2 thread
    assert len(set(keys)) <= 200


# --------------------------------------------------------------- OS-2: atomicita'


def test_scrittura_atomica_permessi_0600_subito(tmp_path):
    key_path = tmp_path / "cfg" / "vault_key.bin"
    no_dpapi = _dpapi_locale()
    vault_key.ensure_vault_key(key_path=key_path, dpapi_func=no_dpapi)
    if sys.platform.startswith("win"):
        return  # su Windows niente permessi POSIX: protegge la DPAPI del profilo
    mode = key_path.stat().st_mode & 0o777
    assert mode == 0o600
    dir_mode = key_path.parent.stat().st_mode & 0o777
    assert dir_mode == 0o700


def test_errore_fra_temporaneo_e_replace_lascia_loriginale_leggibile(
    tmp_path, monkeypatch
):
    path = tmp_path / "cfg" / "target.bin"
    vault_key.atomic_write_bytes(path, b"contenuto-originale")
    assert path.read_bytes() == b"contenuto-originale"

    def boom(*_args, **_kwargs):
        raise OSError("simulato: il disco sparisce proprio ora")

    monkeypatch.setattr(vault_key.os, "replace", boom)
    with pytest.raises(OSError):
        vault_key.atomic_write_bytes(path, b"contenuto-nuovo-mai-scritto")

    # os.replace non e' mai stato chiamato con successo: l'originale c'e'
    # ancora.
    assert path.read_bytes() == b"contenuto-originale"


# --------------------------------------------------------------- OS-3: mai raw su Windows


def test_win32_dpapi_fallita_solleva_errore_mai_raw(tmp_path, monkeypatch):
    monkeypatch.setattr(vault_key.sys, "platform", "win32")
    key_path = tmp_path / "vault_key.bin"

    def no_dpapi(data, unprotect):
        return None  # noqa: E731

    with pytest.raises(vault_key.VaultKeyError):
        vault_key.ensure_vault_key(key_path=key_path, dpapi_func=no_dpapi)

    assert not key_path.exists()
    leftovers = list(tmp_path.glob("**/*"))
    assert not any(
        p.is_file() and p.read_bytes().startswith(b"raw:") for p in leftovers
    )


def test_win32_seal_con_dpapi_fallita_non_scrive_raw(tmp_path, monkeypatch):
    monkeypatch.setattr(vault_key.sys, "platform", "win32")
    key_path = tmp_path / "vault_key.bin"

    def no_dpapi(data, unprotect):
        return None  # noqa: E731

    with pytest.raises(vault_key.VaultKeyError):
        vault_key.seal("segreto", key_path=key_path, dpapi_func=no_dpapi)

    leftovers = list(tmp_path.glob("**/*"))
    assert not any(
        p.is_file() and p.read_bytes().startswith(b"raw:") for p in leftovers
    )
