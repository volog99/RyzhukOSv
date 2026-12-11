"""Catalogo delle shell (spec ambienti-sessioni 6.1 a, criterio 37).

Tutto con `which` finto e ambiente finto: nessuna shell vera parte.
"""

import unittest
from unittest import mock

import pytest

from ryzhuk_os import shells, terminal
from tests.test_ryzhuk_os import ServerCase

PF = r"C:\Program Files"
COMSPEC = r"C:\Windows\system32\cmd.exe"
POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
PWSH = r"C:\Program Files\PowerShell\7\pwsh.exe"
WSL = r"C:\Windows\System32\wsl.exe"
GIT_BASH = r"C:\Program Files\Git\bin\bash.exe"
WSL_BASH = r"C:\Windows\System32\bash.exe"


def fake_which(table: dict):
    """Un `shutil.which` finto: trova solo cio' che e' nella tabella."""
    seen = []

    def which(name):
        seen.append(name)
        return table.get(name)

    which.seen = seen
    return which


WIN_ALL = {
    COMSPEC: COMSPEC,
    "powershell.exe": POWERSHELL,
    "pwsh.exe": PWSH,
    "wsl.exe": WSL,
    GIT_BASH: GIT_BASH,
}
WIN_ENV = {"COMSPEC": COMSPEC, "ProgramFiles": PF}


def win_catalog(table, environ=None):
    env = WIN_ENV if environ is None else environ
    return shells.catalog(fake_which(table), os_name="nt", environ=env)


def win_resolve(shell_id, table, environ=None):
    env = WIN_ENV if environ is None else environ
    return shells.resolve(shell_id, which=fake_which(table), os_name="nt", environ=env)


def test_windows_tutte_presenti_in_ordine():
    found = win_catalog(WIN_ALL)
    assert [s.id for s in found] == ["cmd", "powershell", "pwsh", "wsl", "gitbash"]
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
    assert win_catalog({}) == []


def test_windows_solo_alcune_presenti():
    found = win_catalog({COMSPEC: COMSPEC, "pwsh.exe": PWSH})
    assert [s.id for s in found] == ["cmd", "pwsh"]


def test_gitbash_mai_il_bash_di_system32():
    # `bash` sul PATH di Windows e' spesso WSL: non e' Git Bash.
    table = {"bash.exe": WSL_BASH, "bash": WSL_BASH, WSL_BASH: WSL_BASH}
    found = win_catalog(table)
    assert "gitbash" not in [s.id for s in found]


def test_gitbash_in_system32_rifiutato_anche_se_risalito():
    # Un git finto in System32 non porta mai al bash di WSL.
    table = {"git.exe": r"C:\Windows\System32\git.exe", WSL_BASH: WSL_BASH}
    found = win_catalog(table, environ={"COMSPEC": COMSPEC})
    assert "gitbash" not in [s.id for s in found]


def test_gitbash_che_si_risolve_in_system32_rifiutato():
    # Anche se il percorso di Git porta (per un collegamento) al bash di System32.
    found = win_catalog({GIT_BASH: WSL_BASH})
    assert "gitbash" not in [s.id for s in found]


def test_gitbash_risalito_dal_percorso_di_git():
    other = r"D:\Strumenti\Git\bin\bash.exe"
    table = {"git.exe": r"D:\Strumenti\Git\cmd\git.exe", other: other}
    found = win_catalog(table, environ={"COMSPEC": COMSPEC})
    assert [s.argv for s in found if s.id == "gitbash"] == [(other,)]


def test_gitbash_dal_mingw64_di_git():
    other = r"D:\Git\bin\bash.exe"
    table = {"git.exe": r"D:\Git\mingw64\bin\git.exe", other: other}
    found = win_catalog(table, environ={})
    assert [s.argv for s in found if s.id == "gitbash"] == [(other,)]


def test_cmd_senza_comspec_usa_cmd_exe():
    table = {"cmd.exe": COMSPEC}
    found = win_catalog(table, environ={})
    assert [s.argv for s in found] == [(COMSPEC,)]


def test_shell_mancante_vale_il_default_comspec():
    for empty in (None, "", "   "):
        chosen = win_resolve(empty, WIN_ALL)
        assert chosen.id == "cmd"
        assert chosen.argv == (COMSPEC,)


def test_default_senza_comspec_e_cmd_exe():
    chosen = win_resolve(None, {}, environ={})
    assert chosen.id == "cmd"
    assert chosen.argv == ("cmd.exe",)


def test_scelta_per_id_senza_badare_a_maiuscole_e_spazi():
    assert win_resolve(" PowerShell ", WIN_ALL).argv == (POWERSHELL, "-NoLogo")
    assert win_resolve("gitbash", WIN_ALL).argv == (GIT_BASH,)


def _message(error) -> str:
    text = str(error.value)
    assert "Error" not in text and "Exception" not in text
    return text


def test_id_sconosciuto_errore_in_italiano_con_le_presenti():
    with pytest.raises(shells.ShellError) as error:
        win_resolve("fish", {COMSPEC: COMSPEC, "pwsh.exe": PWSH})
    text = _message(error)
    assert "fish" in text and "sconosciuta" in text
    assert "cmd, pwsh" in text


def test_shell_assente_errore_in_italiano_con_le_presenti():
    with pytest.raises(shells.ShellError) as error:
        win_resolve("powershell", {COMSPEC: COMSPEC})
    text = _message(error)
    assert "powershell" in text and "non e' presente" in text
    assert "cmd" in text


def test_nessuna_shell_presente_lo_dice():
    with pytest.raises(shells.ShellError) as error:
        win_resolve("pwsh", {})
    assert "nessuna shell" in _message(error)


def test_id_non_testo_errore():
    with pytest.raises(shells.ShellError) as error:
        win_resolve(5, WIN_ALL)
    _message(error)


def test_posix_bash_zsh_sh():
    table = {"bash": "/usr/bin/bash", "zsh": "/usr/bin/zsh", "sh": "/bin/sh"}
    found = shells.catalog(fake_which(table), os_name="posix", environ={})
    assert [s.id for s in found] == ["bash", "zsh", "sh"]
    assert {s.newline for s in found} == {"\n"}
    assert [s.id for s in shells.catalog(fake_which({}), os_name="posix", environ={})] == []


def test_posix_default_da_shell_e_ripiego_bin_bash():
    table = {"zsh": "/usr/bin/zsh"}
    chosen = shells.resolve(
        None, which=fake_which(table), os_name="posix", environ={"SHELL": "/usr/bin/zsh"}
    )
    assert (chosen.id, chosen.argv) == ("zsh", ("/usr/bin/zsh",))
    fallback = shells.resolve("", which=fake_which({}), os_name="posix", environ={})
    assert fallback.argv == ("/bin/bash",)


def test_posix_non_offre_le_shell_di_windows():
    with pytest.raises(shells.ShellError):
        shells.resolve(
            "powershell", which=fake_which({"bash": "/bin/bash"}), os_name="posix", environ={}
        )


def test_default_coincide_con_terminal_default_shell():
    assert list(shells.resolve(None, which=lambda _name: None).argv) == terminal.default_shell()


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
    def _patched(self, table):
        real_catalog, real_resolve = shells.catalog, shells.resolve
        return (
            mock.patch.object(
                self.server_module.shells,
                "catalog",
                lambda: real_catalog(fake_which(table), os_name="nt", environ=WIN_ENV),
            ),
            mock.patch.object(
                self.server_module.shells,
                "resolve",
                lambda shell_id: real_resolve(
                    shell_id, which=fake_which(table), os_name="nt", environ=WIN_ENV
                ),
            ),
        )

    def test_elenca_solo_le_presenti_e_scrive_il_registro(self):
        catalog_patch, resolve_patch = self._patched({COMSPEC: COMSPEC, "pwsh.exe": PWSH})
        with catalog_patch, resolve_patch:
            status, body = self.call("GET", "/api/shell")
        self.assertEqual(status, 200)
        self.assertEqual([s["id"] for s in body["shells"]], ["cmd", "pwsh"])
        self.assertEqual(body["default"], "cmd")
        rows = self.server_module.STORE.ledger.read(limit=20)
        self.assertTrue(
            any(r.get("action") == "sessioni_lettura" and r.get("actor") == "capo" for r in rows)
        )

    def test_nessuna_shell_lista_vuota(self):
        catalog_patch, resolve_patch = self._patched({})
        with catalog_patch, resolve_patch:
            status, body = self.call("GET", "/api/shell")
        self.assertEqual(status, 200)
        self.assertEqual(body["shells"], [])

    def test_solo_il_proprietario(self):
        with mock.patch.object(self.server_module, "is_admin", lambda: False):
            status, body = self.call("GET", "/api/shell")
        self.assertEqual(status, 403)
        self.assertIn("proprietario", body["error"])


if __name__ == "__main__":
    unittest.main()
