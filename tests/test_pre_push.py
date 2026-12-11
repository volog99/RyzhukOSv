"""L'hook `.githooks/pre-push` lancia mypy (con baseline) solo nel cloud e solo se cambiano file Python."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".githooks" / "pre-push"
pytestmark = pytest.mark.skipif(
    not shutil.which("bash") or not shutil.which("git"), reason="servono bash e git"
)

# mypy finto: lascia un segno e fallisce, così si vede se l'hook l'ha lanciato e se ne rispetta l'esito
_FAKE_MYPY = "import pathlib\npathlib.Path('mypy-lanciato').write_text('si')\nraise SystemExit(1)\n"
_OK = "raise SystemExit(0)\n"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _repo(tmp_path: Path, changed: str, fake_mypy: str = _FAKE_MYPY) -> Path:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / ".githooks").mkdir()
    shutil.copy(HOOK, repo / ".githooks" / "pre-push")
    (repo / "scripts" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "scripts" / "mypy_baseline.py").write_text(fake_mypy, encoding="utf-8")
    for name in ("controlla_errori", "estratto_errori", "controlla_radice", "controlla_ignorati"):
        (repo / "scripts" / f"{name}.py").write_text(_OK, encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", ".")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / changed).write_text("x = 1\n", encoding="utf-8")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", ".")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "cambio")
    return repo


def _push(repo: Path, remote: str | None, extra: dict | None = None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_REMOTE"}
    env["RUFF"] = "true"  # ruff non è sotto prova qui
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    if remote is not None:
        env["CLAUDE_CODE_REMOTE"] = remote
    env.update(extra or {})
    return subprocess.run(
        ["bash", ".githooks/pre-push"],
        cwd=repo,
        env=env,
        input="",
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_nel_cloud_con_file_python_mypy_gira_e_ferma_il_push(tmp_path):
    repo = _repo(tmp_path, "scripts/nuovo.py")
    r = _push(repo, "true")
    assert (repo / "mypy-lanciato").exists()
    assert r.returncode == 1 and "mypy" in r.stdout


def test_nel_cloud_mypy_assente_dice_che_manca_e_non_di_correggere_i_tipi(tmp_path):
    repo = _repo(tmp_path, "scripts/nuovo.py", _FAKE_MYPY.replace("SystemExit(1)", "SystemExit(2)"))
    r = _push(repo, "true")
    assert r.returncode == 1 and "mypy manca" in r.stdout
    assert "correggi i tipi" not in r.stdout


def test_sul_pc_mypy_resta_in_ci(tmp_path):
    repo = _repo(tmp_path, "scripts/nuovo.py")
    r = _push(repo, None)
    assert not (repo / "mypy-lanciato").exists()
    assert r.returncode == 0, r.stdout + r.stderr


def test_nel_cloud_senza_file_python_mypy_non_gira(tmp_path):
    repo = _repo(tmp_path, "nota.md")
    r = _push(repo, "true")
    assert not (repo / "mypy-lanciato").exists()
    assert r.returncode == 0, r.stdout + r.stderr


def test_nel_cloud_senza_mypy_il_messaggio_lo_dice(tmp_path):
    repo = _repo(tmp_path, "scripts/nuovo.py")
    finto = tmp_path / "senza_mypy"
    finto.mkdir()
    (finto / "mypy.py").write_text("raise ImportError('assente')\n", encoding="utf-8")
    r = _push(repo, "true", {"PYTHONPATH": str(finto)})
    assert not (repo / "mypy-lanciato").exists()
    assert r.returncode == 1 and "mypy non installato" in r.stdout
