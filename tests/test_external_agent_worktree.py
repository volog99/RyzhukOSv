"""S16a: la copia del progetto che va a una CLI di terzi non porta segreti ne' dati.

Solo file finti in cartelle temporanee: mai il `data/`, il `.env` o il vault veri.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from ryzhuk_os import worktree
from ryzhuk_os.contracts.external_agent import DEFAULT_EXCLUSIONS


def _libero() -> str:
    return ""


def _scrivi(path: Path, testo: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(testo, encoding="utf-8")


@pytest.fixture
def progetto(tmp_path: Path) -> Path:
    sorgente = tmp_path / "progetto"
    _scrivi(sorgente / "README.md", "ciao")
    _scrivi(sorgente / "src" / "app.py", "print('ok')\n")
    _scrivi(sorgente / "src" / "data_utils.py", "# nome simile, ma legittimo\n")
    _scrivi(sorgente / "docs" / "data" / "schema.md", "dati annidati: non e' la radice\n")
    _scrivi(sorgente / ".env", "OPENAI_API_KEY=sk-finta\n")
    _scrivi(sorgente / ".env.local", "SEGRETO=finto\n")
    _scrivi(sorgente / "data" / "x.db", "db finto")
    _scrivi(sorgente / "vault" / "k", "chiave finta")
    _scrivi(sorgente / ".git" / "config", "[core]\n")
    _scrivi(sorgente / "sub" / ".env", "ANNIDATO=finto\n")
    return sorgente


def _tutti(radice: Path) -> set[str]:
    return {p.relative_to(radice).as_posix() for p in radice.rglob("*")}


def test_la_copia_non_contiene_env_data_e_vault(progetto: Path, tmp_path: Path):
    destinazione = tmp_path / "copia"
    esito = worktree.snapshot_for_external_agent(progetto, destinazione, _libero)
    presenti = _tutti(destinazione)
    assert "README.md" in presenti
    assert "src/app.py" in presenti
    assert "src/data_utils.py" in presenti
    assert "docs/data/schema.md" in presenti
    for vietato in (".env", ".env.local", "data", "data/x.db", "vault", "vault/k", ".git"):
        assert vietato not in presenti
    assert "sub/.env" not in presenti
    assert esito.files == 4
    assert esito.bytes > 0
    assert ".env" in esito.skipped
    assert "data" in esito.skipped


def test_maiuscole_di_windows_considerate(tmp_path: Path):
    sorgente = tmp_path / "progetto"
    _scrivi(sorgente / "ok.txt")
    _scrivi(sorgente / ".ENV", "SEGRETO=finto\n")
    _scrivi(sorgente / "Data" / "x.db", "db finto")
    _scrivi(sorgente / "VAULT" / "k", "chiave finta")
    destinazione = tmp_path / "copia"
    worktree.snapshot_for_external_agent(sorgente, destinazione, _libero)
    assert _tutti(destinazione) == {"ok.txt"}


def test_punti_e_spazi_finali_non_aggirano_le_esclusioni():
    # Su Windows «data.» e «.env » aprono gli stessi file di «data» e «.env».
    assert worktree.snapshot_excludes("data.", DEFAULT_EXCLUSIONS)
    assert worktree.snapshot_excludes(".env ", DEFAULT_EXCLUSIONS)
    assert worktree.snapshot_excludes("vault. ./k", DEFAULT_EXCLUSIONS)
    assert not worktree.snapshot_excludes("docs/data/x", DEFAULT_EXCLUSIONS)
    assert not worktree.snapshot_excludes("", DEFAULT_EXCLUSIONS)


def _collega_cartella(link: Path, bersaglio: Path) -> None:
    """Symlink, o junction su Windows quando i symlink non sono concessi."""
    try:
        os.symlink(bersaglio, link, target_is_directory=True)
        return
    except OSError:
        if sys.platform != "win32":
            raise
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(bersaglio)],
        check=True,
        capture_output=True,
    )


def test_symlink_e_junction_non_si_seguono(progetto: Path, tmp_path: Path):
    fuori = tmp_path / "fuori"
    _scrivi(fuori / "segreto.txt", "non deve uscire")
    _collega_cartella(progetto / "scorciatoia", fuori)
    _collega_cartella(progetto / "dati_veri", progetto / "data")
    destinazione = tmp_path / "copia"
    esito = worktree.snapshot_for_external_agent(progetto, destinazione, _libero)
    presenti = _tutti(destinazione)
    assert not any(p.startswith("scorciatoia") for p in presenti)
    assert not any(p.startswith("dati_veri") for p in presenti)
    assert "scorciatoia" in esito.skipped
    assert "dati_veri" in esito.skipped


def test_symlink_a_un_file_non_si_segue(progetto: Path, tmp_path: Path):
    try:
        os.symlink(progetto / ".env", progetto / "innocuo.txt")
    except OSError:
        pytest.skip("symlink a file non concessi su questa macchina")
    destinazione = tmp_path / "copia"
    worktree.snapshot_for_external_agent(progetto, destinazione, _libero)
    assert "innocuo.txt" not in _tutti(destinazione)


def test_destinazione_non_vuota_rifiutata_e_lasciata_intatta(progetto: Path, tmp_path: Path):
    destinazione = tmp_path / "copia"
    _scrivi(destinazione / "lavoro.txt", "non toccare")
    with pytest.raises(worktree.SnapshotRefused, match="vuota"):
        worktree.snapshot_for_external_agent(progetto, destinazione, _libero)
    assert (destinazione / "lavoro.txt").read_text(encoding="utf-8") == "non toccare"
    assert _tutti(destinazione) == {"lavoro.txt"}


def test_destinazione_dentro_la_sorgente_rifiutata(progetto: Path):
    with pytest.raises(worktree.SnapshotRefused):
        worktree.snapshot_for_external_agent(progetto, progetto / "copia", _libero)


def test_sorgente_mancante_o_vuota(tmp_path: Path):
    with pytest.raises(worktree.SnapshotRefused):
        worktree.snapshot_for_external_agent(tmp_path / "manca", tmp_path / "copia", _libero)
    with pytest.raises(worktree.SnapshotRefused):
        worktree.snapshot_for_external_agent("", tmp_path / "copia", _libero)
    vuota = tmp_path / "vuota"
    vuota.mkdir()
    esito = worktree.snapshot_for_external_agent(vuota, tmp_path / "copia2", _libero)
    assert esito.files == 0
    assert _tutti(tmp_path / "copia2") == set()


def test_freno_prima_della_copia(progetto: Path, tmp_path: Path):
    destinazione = tmp_path / "copia"
    with pytest.raises(worktree.SnapshotRefused, match="freno"):
        worktree.snapshot_for_external_agent(
            progetto, destinazione, lambda: "tutto fermo: il freno e' tirato dal pannello"
        )
    assert not destinazione.exists()


def test_freno_durante_la_copia_pulisce(progetto: Path, tmp_path: Path):
    chiamate = []

    def freno() -> str:
        chiamate.append(1)
        return "questo agente e' in pausa" if len(chiamate) > 2 else ""

    destinazione = tmp_path / "copia"
    with pytest.raises(worktree.SnapshotRefused, match="pausa"):
        worktree.snapshot_for_external_agent(progetto, destinazione, freno)
    assert not destinazione.exists()


def test_freno_anche_nelle_cartelle_escluse(tmp_path: Path):
    # LOW di S16a: la ricerca dei collegamenti fisici scorre le cartelle escluse; il freno vale
    # anche li' (una `data/` enorme non deve tenere ferma la copia col freno tirato)
    progetto = tmp_path / "progetto"
    for cartella in ("data/a", "data/b", ".git/objects"):
        (progetto / cartella).mkdir(parents=True)
        (progetto / cartella / "f.txt").write_text("x", encoding="utf-8")
    chiamate = []

    def freno() -> str:
        chiamate.append(1)
        return "" if len(chiamate) == 1 else "tutto fermo: il freno e' tirato dal pannello"

    destinazione = tmp_path / "copia"
    with pytest.raises(worktree.SnapshotRefused, match="freno"):
        worktree.snapshot_for_external_agent(progetto, destinazione, freno)
    assert not destinazione.exists()


def test_freno_obbligatorio(progetto: Path, tmp_path: Path):
    with pytest.raises(TypeError):
        worktree.snapshot_for_external_agent(progetto, tmp_path / "copia")  # type: ignore[call-arg]
    with pytest.raises(worktree.SnapshotRefused):
        worktree.snapshot_for_external_agent(progetto, tmp_path / "copia", None)  # type: ignore[arg-type]


def test_limite_di_byte(progetto: Path, tmp_path: Path):
    destinazione = tmp_path / "copia"
    with pytest.raises(worktree.SnapshotRefused, match="limite"):
        worktree.snapshot_for_external_agent(progetto, destinazione, _libero, max_bytes=5)
    assert not destinazione.exists()


def test_esclusioni_in_piu(progetto: Path, tmp_path: Path):
    destinazione = tmp_path / "copia"
    worktree.snapshot_for_external_agent(
        progetto, destinazione, _libero, exclusions=DEFAULT_EXCLUSIONS + ("docs",)
    )
    assert not any(p.startswith("docs") for p in _tutti(destinazione))


def test_esclusioni_vuote_tengono_le_predefinite(progetto: Path, tmp_path: Path):
    destinazione = tmp_path / "copia"
    worktree.snapshot_for_external_agent(progetto, destinazione, _libero, exclusions=())
    assert ".env" not in _tutti(destinazione)
    assert "data" not in _tutti(destinazione)


def test_controllo_finale_chiude_in_caso_di_dubbio(tmp_path: Path):
    copia = tmp_path / "copia"
    _scrivi(copia / "ok.txt")
    assert worktree.snapshot_problem(copia, DEFAULT_EXCLUSIONS) == ""
    _scrivi(copia / "Data" / "x.db")
    assert "Data" in worktree.snapshot_problem(copia, DEFAULT_EXCLUSIONS)


def test_git_envrc_e_file_env_esclusi_a_ogni_profondita(progetto: Path, tmp_path: Path):
    _scrivi(progetto / "vendor" / "lib" / ".git" / "config", "[core]\n")
    _scrivi(progetto / ".envrc", "export SEGRETO=finto\n")
    _scrivi(progetto / "conf" / "prod.env", "SEGRETO=finto\n")
    _scrivi(progetto / ".gitignore", "data/\n")
    destinazione = tmp_path / "copia"
    esito = worktree.snapshot_for_external_agent(progetto, destinazione, _libero)
    presenti = _tutti(destinazione)
    assert "vendor/lib/.git" not in presenti
    assert ".envrc" not in presenti and "conf/prod.env" not in presenti
    assert ".gitignore" in presenti and "vendor/lib" in presenti
    assert "vendor/lib/.git" in esito.skipped


def test_file_bloccato_finisce_tra_i_saltati(progetto: Path, tmp_path: Path, monkeypatch):
    vero = worktree.shutil.copy2

    def copia(sorgente, destinazione, **kw):
        if str(sorgente).endswith("app.py"):
            Path(destinazione).write_text("parziale", encoding="utf-8")
            raise PermissionError(13, "file in uso da un altro processo")
        return vero(sorgente, destinazione, **kw)

    monkeypatch.setattr(worktree.shutil, "copy2", copia)
    destinazione = tmp_path / "copia"
    esito = worktree.snapshot_for_external_agent(progetto, destinazione, _libero)
    assert "src/app.py" in esito.skipped
    assert not (destinazione / "src" / "app.py").exists()
    assert (destinazione / "README.md").exists()
    assert esito.files == 3


def test_percorso_troppo_lungo_finisce_tra_i_saltati(progetto: Path, tmp_path: Path, monkeypatch):
    vero = Path.mkdir

    def crea(self, *a, **kw):
        if self.name == "docs":
            raise OSError(206, "nome del file troppo lungo")
        return vero(self, *a, **kw)

    monkeypatch.setattr(worktree.Path, "mkdir", crea)
    destinazione = tmp_path / "copia"
    esito = worktree.snapshot_for_external_agent(progetto, destinazione, _libero)
    assert "docs" in esito.skipped
    assert not (destinazione / "docs").exists()
    assert (destinazione / "src" / "app.py").exists()


def test_cartella_illeggibile_saltata_e_radice_illeggibile_rifiutata(
    progetto: Path, tmp_path: Path, monkeypatch
):
    vero = os.scandir
    negate = {"progetto"}

    def leggi(cartella="."):
        # su Linux `shutil.rmtree` chiama `os.scandir` con un descrittore intero
        if isinstance(cartella, (str, os.PathLike)) and Path(cartella).name in negate:
            raise PermissionError(13, "accesso negato")
        return vero(cartella)

    monkeypatch.setattr(worktree.os, "scandir", leggi)
    destinazione = tmp_path / "copia"
    with pytest.raises(worktree.SnapshotRefused, match="non si legge"):
        worktree.snapshot_for_external_agent(progetto, destinazione, _libero)
    assert not destinazione.exists() or not any(destinazione.iterdir())

    negate.clear()
    negate.add("src")
    esito = worktree.snapshot_for_external_agent(progetto, tmp_path / "copia2", _libero)
    assert "src" in esito.skipped
    assert (tmp_path / "copia2" / "README.md").exists()


def test_collegamento_fisico_a_un_escluso_non_entra(progetto: Path, tmp_path: Path):
    collegato = progetto / "src" / "copia.db"
    try:
        os.link(progetto / "data" / "x.db", collegato)
    except OSError:
        pytest.skip("collegamenti fisici non disponibili su questo disco")
    destinazione = tmp_path / "copia"
    esito = worktree.snapshot_for_external_agent(progetto, destinazione, _libero)
    assert not (destinazione / "src" / "copia.db").exists()
    assert "src/copia.db" in esito.skipped
    assert (destinazione / "src" / "app.py").exists()


class _Info:
    def __init__(self, attributi: int, tag: int) -> None:
        self.st_file_attributes = attributi
        self.st_reparse_tag = tag


class _Voce:
    def __init__(self, info: _Info, path: str = "") -> None:
        self._info = info
        self.path = path

    def is_symlink(self) -> bool:
        return False

    def stat(self, follow_symlinks: bool = True) -> _Info:
        return self._info


def test_solo_i_name_surrogate_sono_collegamenti():
    reparse = 0x400
    # junction (IO_REPARSE_TAG_MOUNT_POINT) e symlink: name surrogate, non si seguono
    assert worktree._is_link(_Voce(_Info(reparse, 0xA0000003)))
    assert worktree._is_link(_Voce(_Info(reparse, 0xA000000C)))
    # segnaposto di OneDrive (IO_REPARSE_TAG_CLOUD_6): file vero, si copia
    assert not worktree._is_link(_Voce(_Info(reparse, 0x9000601A)))
    # file normale
    assert not worktree._is_link(_Voce(_Info(0x20, 0)))
    # reparse point senza tag leggibile: nel dubbio non si segue
    assert worktree._is_link(_Voce(_Info(reparse, 0), path=""))
