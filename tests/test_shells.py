"""Catalogo delle shell (spec ambienti-sessioni 6.1 a, criterio 37).

Tutto con `which` finto (un disco finto: l'insieme dei file che esistono) e
ambiente finto: nessuna shell vera parte.
"""

import os
import unittest
from unittest import mock

import pytest

from ryzhuk_os import shells, terminal
from tests.test_ryzhuk_os import ServerCase

PF = r"C:\Program Files"
ROOT = r"C:\Windows"
SYS32 = r"C:\Windows\System32"
COMSPEC = r"C:\Windows\System32\cmd.exe"
PS_DIR = r"C:\Windows\System32\WindowsPowerShell\v1.0"
POWERSHELL = PS_DIR + r"\powershell.exe"
PWSH_DIR = r"C:\Program Files\PowerShell\7"
PWSH = PWSH_DIR + r"\pwsh.exe"
WSL = r"C:\Windows\System32\wsl.exe"
GIT_BASH = r"C:\Program Files\Git\bin\bash.exe"
WSL_BASH = r"C:\Windows\System32\bash.exe"
WIN_PATH = ";".join([SYS32, PS_DIR + "\\", f'"{PWSH_DIR}"', ".", "bin", ""])


def fake_which(files):
    """Un `shutil.which` finto: trova solo i file del disco finto."""
    seen = []

    def which(name):
        seen.append(name)
        return name if name in files else None

    which.seen = seen
    return which


WIN_ALL = {COMSPEC, POWERSHELL, PWSH, WSL, GIT_BASH}
WIN_ENV = {"COMSPEC": COMSPEC, "ProgramFiles": PF, "SystemRoot": ROOT, "PATH": WIN_PATH}


def win_catalog(files, environ=None, which=None):
    env = WIN_ENV if environ is None else environ
    return shells.catalog(which or fake_which(files), os_name="nt", environ=env)


def win_resolve(shell_id, files, environ=None):
    env = WIN_ENV if environ is None else environ
    return shells.resolve(shell_id, which=fake_which(files), os_name="nt", environ=env)


def ids(found):
    return [s.id for s in found]


def test_windows_tutte_presenti_in_ordine():
    found = win_catalog(WIN_ALL)
    assert ids(found) == ["cmd", "powershell", "pwsh", "wsl", "gitbash"]
    by_id = {s.id: s for s in found}
    assert by_id["cmd"].argv == (COMSPEC,)
    assert by_id["powershell"].argv == (POWERSHELL, "-NoLogo")
    assert by_id["pwsh"].argv == (PWSH, "-NoLogo")
    assert by_id["wsl"].argv == (WSL,)
    assert by_id["gitbash"].argv == (GIT_BASH,)
    # ConPTY vuole CR come a capo (terminal.py, _WinPty.write).
    assert {s.newline for s in found} == {"\r"}
    assert {s.exit_command for s in found} == {"exit"}


def test_windows_nessuna_presente():
    assert win_catalog(set()) == []


def test_windows_solo_alcune_presenti():
    assert ids(win_catalog({COMSPEC, PWSH})) == ["cmd", "pwsh"]


def test_which_chiamato_solo_con_percorsi_assoluti():
    # Mai un nome nudo: su Windows `which` cercherebbe prima nella cartella corrente.
    which = fake_which(WIN_ALL)
    win_catalog(WIN_ALL, which=which)
    assert which.seen
    for asked in which.seen:
        assert shells._is_absolute(asked, True), asked


def test_risultati_relativi_scartati():
    # Un `.\pwsh.exe` piantato nella cartella corrente non diventa una shell.
    for planted in (r".\pwsh.exe", r"bin\bash.exe", "pwsh.exe", r"C:pwsh.exe", r"\pwsh.exe"):
        assert win_catalog(WIN_ALL, which=lambda _name, p=planted: p) == []
    posix = shells.catalog(lambda _name: "./bash", os_name="posix", environ={"PATH": "/bin"})
    assert posix == []


def test_cartelle_relative_del_path_ignorate():
    which = fake_which({r"bin\pwsh.exe", r".\pwsh.exe"})
    found = win_catalog(set(), environ={"PATH": ".;bin;;"}, which=which)
    assert found == []
    assert all(shells._is_absolute(asked, True) for asked in which.seen)


def test_gitbash_mai_il_bash_di_system32():
    # `bash` sul PATH di Windows e' spesso WSL: non e' Git Bash.
    assert "gitbash" not in ids(win_catalog({WSL_BASH}))


def test_gitbash_che_si_risolve_in_system32_rifiutato():
    # Anche se il percorso di Git porta (per un collegamento) al bash di System32.
    def which(name):
        return WSL_BASH if name == GIT_BASH else None

    assert "gitbash" not in ids(win_catalog(set(), which=which))


def test_gitbash_risalito_da_git_cmd():
    other = r"D:\Strumenti\Git\bin\bash.exe"
    files = {r"D:\Strumenti\Git\cmd\git.exe", other}
    env = {"PATH": r"D:\Strumenti\Git\cmd"}
    assert [s.argv for s in win_catalog(files, environ=env)] == [(other,)]


def test_gitbash_risalito_da_mingw64_bin_e_portablegit():
    other = r"D:\PortableGit\bin\bash.exe"
    files = {r"D:\PortableGit\mingw64\bin\git.exe", other}
    env = {"PATH": r"D:\PortableGit\mingw64\bin"}
    assert [s.argv for s in win_catalog(files, environ=env)] == [(other,)]


def test_gitbash_non_risale_da_cartelle_estranee():
    # Un git.exe in una cartella qualunque non porta a un bash qualunque.
    files = {r"D:\Strumenti\bin\git.exe", r"D:\bin\bash.exe", r"D:\Strumenti\bin\bin\bash.exe"}
    env = {"PATH": r"D:\Strumenti\bin"}
    assert win_catalog(files, environ=env) == []


def test_cmd_senza_comspec_usa_system32():
    env = {"SystemRoot": ROOT}
    assert [s.argv for s in win_catalog({COMSPEC}, environ=env)] == [(COMSPEC,)]


def test_comspec_relativo_o_rotto_ripiega_su_system32():
    for broken in ("cmd.exe", r".\cmd.exe", r"C:\non\esiste\cmd.exe"):
        env = {"COMSPEC": broken, "SystemRoot": ROOT}
        assert [s.argv for s in win_catalog({COMSPEC}, environ=env)] == [(COMSPEC,)]


def test_senza_comspec_ne_systemroot_niente_cmd_relativo():
    which = fake_which({"cmd.exe"})
    assert win_catalog({"cmd.exe"}, environ={}, which=which) == []
    assert "cmd.exe" not in which.seen


def test_shell_mancante_vale_il_default_comspec():
    for empty in (None, "", "   "):
        chosen = win_resolve(empty, WIN_ALL)
        assert chosen.id == "cmd"
        assert chosen.argv == (COMSPEC,)


def test_default_assente_e_errore_chiaro():
    with pytest.raises(shells.ShellError) as error:
        win_resolve(None, {PWSH}, environ={"COMSPEC": r"C:\rotto\cmd.exe", "PATH": PWSH_DIR})
    text = _message(error)
    assert "predefinita" in text and "pwsh" in text


def test_scelta_per_id_senza_badare_a_maiuscole_e_spazi():
    assert win_resolve(" PowerShell ", WIN_ALL).argv == (POWERSHELL, "-NoLogo")
    assert win_resolve("gitbash", WIN_ALL).argv == (GIT_BASH,)


def _message(error) -> str:
    text = str(error.value)
    assert "Error" not in text and "Exception" not in text
    return text


def test_id_sconosciuto_errore_in_italiano_con_le_presenti():
    with pytest.raises(shells.ShellError) as error:
        win_resolve("fish", {COMSPEC, PWSH})
    text = _message(error)
    assert "fish" in text and "sconosciuta" in text
    assert "cmd, pwsh" in text


def test_shell_assente_errore_in_italiano_con_le_presenti():
    with pytest.raises(shells.ShellError) as error:
        win_resolve("powershell", {COMSPEC})
    text = _message(error)
    assert "powershell" in text and "non e' presente" in text
    assert "cmd" in text


def test_nessuna_shell_presente_lo_dice():
    with pytest.raises(shells.ShellError) as error:
        win_resolve("pwsh", set())
    assert "nessuna shell" in _message(error)


def test_id_non_testo_errore():
    with pytest.raises(shells.ShellError) as error:
        win_resolve(5, WIN_ALL)
    _message(error)


POSIX_ENV = {"PATH": "/usr/bin:/bin:.:bin:"}


def test_posix_bash_zsh_sh():
    files = {"/usr/bin/bash", "/usr/bin/zsh", "/bin/sh"}
    found = shells.catalog(fake_which(files), os_name="posix", environ=POSIX_ENV)
    assert ids(found) == ["bash", "zsh", "sh"]
    assert {s.newline for s in found} == {"\n"}
    assert shells.catalog(fake_which(set()), os_name="posix", environ=POSIX_ENV) == []


def test_posix_default_da_shell_e_ripiego_bin_bash():
    files = {"/opt/zsh/bin/zsh", "/bin/bash"}
    env = {**POSIX_ENV, "SHELL": "/opt/zsh/bin/zsh"}
    chosen = shells.resolve(None, which=fake_which(files), os_name="posix", environ=env)
    assert (chosen.id, chosen.argv) == ("zsh", ("/opt/zsh/bin/zsh",))
    fallback = shells.resolve("", which=fake_which(files), os_name="posix", environ=POSIX_ENV)
    assert (fallback.id, fallback.argv) == ("bash", ("/bin/bash",))


def test_posix_shell_sconosciuta_come_default_ripiega_su_bash():
    env = {**POSIX_ENV, "SHELL": "/usr/bin/fish"}
    files = {"/usr/bin/fish", "/usr/bin/bash"}
    chosen = shells.resolve(None, which=fake_which(files), os_name="posix", environ=env)
    assert chosen.id == "bash"
    with pytest.raises(shells.ShellError):
        shells.resolve(None, which=fake_which({"/usr/bin/fish"}), os_name="posix", environ=env)


def test_posix_non_offre_le_shell_di_windows():
    with pytest.raises(shells.ShellError):
        shells.resolve(
            "powershell", which=fake_which({"/bin/bash"}), os_name="posix", environ=POSIX_ENV
        )


def test_default_coincide_con_terminal_default_shell():
    expected = terminal.default_shell()
    name = os.path.basename(expected[0]).lower()
    if not os.path.isabs(expected[0]) or name not in ("cmd.exe", "bash", "zsh", "sh"):
        pytest.skip("la shell di sistema di questa macchina non e' nel catalogo")
    assert list(shells.resolve(None).argv) == expected


def test_as_dict_per_la_plancia():
    item = win_catalog(WIN_ALL)[1].as_dict()
    assert item == {
        "id": "powershell",
        "label": "Windows PowerShell",
        "command": [POWERSHELL, "-NoLogo"],
        "newline": "\r",
        "exit": "exit",
    }


class TestShellRoute(ServerCase):
    def _patched(self, files, environ=None):
        env = WIN_ENV if environ is None else environ
        real_catalog, real_resolve = shells.catalog, shells.resolve
        return (
            mock.patch.object(
                self.server_module.shells,
                "catalog",
                lambda *_a, **_k: real_catalog(fake_which(files), os_name="nt", environ=env),
            ),
            mock.patch.object(
                self.server_module.shells,
                "resolve",
                lambda shell_id: real_resolve(
                    shell_id, which=fake_which(files), os_name="nt", environ=env
                ),
            ),
        )

    def test_elenca_solo_le_presenti_e_scrive_il_registro(self):
        catalog_patch, resolve_patch = self._patched({COMSPEC, PWSH})
        with catalog_patch, resolve_patch:
            status, body = self.call("GET", "/api/shell")
        self.assertEqual(status, 200)
        self.assertEqual([s["id"] for s in body["shells"]], ["cmd", "pwsh"])
        self.assertEqual(body["default"], "cmd")
        rows = self.server_module.STORE.ledger.read(limit=20)
        self.assertTrue(
            any(r.get("action") == "sessioni_lettura" and r.get("actor") == "capo" for r in rows)
        )

    def test_nessuna_shell_lista_vuota_e_default_nullo(self):
        catalog_patch, resolve_patch = self._patched(set())
        with catalog_patch, resolve_patch:
            status, body = self.call("GET", "/api/shell")
        self.assertEqual(status, 200)
        self.assertEqual(body["shells"], [])
        self.assertIsNone(body["default"])

    def test_default_rotto_non_e_un_id_assente(self):
        env = {"COMSPEC": r"C:\rotto\cmd.exe", "PATH": PWSH_DIR}
        catalog_patch, resolve_patch = self._patched({PWSH}, environ=env)
        with catalog_patch, resolve_patch:
            status, body = self.call("GET", "/api/shell")
        self.assertEqual(status, 200)
        self.assertEqual([s["id"] for s in body["shells"]], ["pwsh"])
        self.assertIsNone(body["default"])

    def test_solo_il_proprietario(self):
        with mock.patch.object(self.server_module, "is_admin", lambda: False):
            status, body = self.call("GET", "/api/shell")
        self.assertEqual(status, 403)
        self.assertIn("proprietario", body["error"])


if __name__ == "__main__":
    unittest.main()
