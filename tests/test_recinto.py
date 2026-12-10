"""PG0a «Recinto»: un agente non legge le chiavi della plancia.

Dati finti in `tmp_path`, nessuna rete, nessun Docker vero: il contenitore si
finge (si controlla il comando che partirebbe), il terminale si finge con un
processo che esegue davvero il comando nella cartella data.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from ryzhuk_os import enclosure, mentions, permissions, providers, sandbox
from ryzhuk_os import files as project_files
from ryzhuk_os import terminal as terminal_mod
from ryzhuk_os.code_index import CodeIndex
from ryzhuk_os.hub import Hub
from ryzhuk_os.store import Store

FAKE_KEY = "CHIAVE-FINTA-0123456789abcdef"
DATA_FILES = ["fernet.key", "hub.sqlite3", "token.txt"]


@pytest.fixture
def plancia(tmp_path):
    """Una radice di plancia finta, con `data/fernet.key` finto."""
    root = tmp_path / "plancia"
    (root / "data").mkdir(parents=True)
    for name in DATA_FILES:
        (root / "data" / name).write_text(FAKE_KEY, encoding="utf-8")
    for sub in ("ryzhuk_os", "scripts", ".githooks"):
        (root / sub).mkdir()
    return root


def _reader(tmp_path: Path, target: Path) -> str:
    """Una CLI finta che legge un file con il percorso assoluto e lo stampa."""
    script = tmp_path / "lettore.py"
    script.write_text(
        f"import sys\nsys.stdin.read()\nprint(open(r'{target}', encoding='utf-8').read())\n",
        encoding="utf-8",
    )
    return f'"{sys.executable}" "{script}"'


class ShellTerminal:
    """Finto PTY: esegue davvero ogni comando nella sua cartella.

    Se la sessione e' un contenitore (argv `docker ...`) non esegue niente:
    in CI Docker non c'e', si controlla solo il comando che partirebbe.
    """

    made: list = []
    ran: list = []

    def __init__(self, command=None, cwd=None, cols=80, rows=24):
        self.argv = terminal_mod.split_command(command) if command else None
        self.cwd = cwd
        ShellTerminal.made.append(self)

    def alive(self):
        return True

    def run(self, command, timeout=20.0, settle=0.3):
        ShellTerminal.ran.append(command)
        if self.argv and self.argv[0] == "docker":
            return {"output": "(nel contenitore)", "code": 0, "closed": False}
        done = subprocess.run(
            command, shell=True, cwd=self.cwd, capture_output=True, text=True, timeout=30
        )
        return {"output": done.stdout + done.stderr, "code": done.returncode, "closed": False}


@pytest.fixture
def hub(tmp_path, monkeypatch):
    store = Store(tmp_path / "archivio" / "hub.sqlite3")
    events: list = []
    ShellTerminal.made = []
    ShellTerminal.ran = []
    monkeypatch.setattr(terminal_mod, "Terminal", ShellTerminal)
    return Hub(store, events.append)


@pytest.fixture(autouse=True)
def recinto(plancia, monkeypatch):
    """La plancia finta e' la radice; Docker spento; nessun aggancio rimasto."""
    monkeypatch.setattr(enclosure, "ROOT", plancia)
    monkeypatch.setattr(sandbox, "available", lambda: False)
    enclosure.install()
    yield
    enclosure.install()


def _mission_agent(command, **params):
    return {
        "id": "a1",
        "kind": "terminal",
        "params": {"command": command, "createdBy": "missione:m1", **params},
    }


def _ask(agent, text="x"):
    chunks: list = []
    providers.run(agent, "", "", [{"role": "user", "content": text}], chunks.append)
    return "".join(chunks)


# -- agenti terminal creati da una missione (comando scelto dal modello) ------


def test_missione_docker_spento_e_permesso_spento_rifiuta_con_motivo(hub, tmp_path, plancia):
    hub.store.set_setting("cap.fuori_recinto", permissions.OFF)
    agent = _mission_agent(_reader(tmp_path, plancia / "data" / "fernet.key"))
    with pytest.raises(providers.ProviderError, match="fuori dal recinto"):
        _ask(agent)
    audit = hub.store.audit(kind="fuori_recinto")
    assert audit and audit[0]["outcome"] == "rifiutato"


def test_missione_docker_spento_e_permesso_acceso_passa_e_si_annota(hub, tmp_path):
    hub.store.set_setting("cap.fuori_recinto", permissions.ON)
    script = tmp_path / "eco.py"
    script.write_text("import sys\nsys.stdin.read()\nprint('ciao')\n", encoding="utf-8")
    assert "ciao" in _ask(_mission_agent(f'"{sys.executable}" "{script}"'))
    audit = hub.store.audit(kind="fuori_recinto")
    assert audit and audit[0]["outcome"] == "fatto"
    assert "fuori dal recinto" in audit[0]["detail"]
    # La richiesta mostra il comando vero, quello che parte davvero.
    assert str(script) in audit[0]["detail"]
    assert os.path.normcase(sys.executable) in os.path.normcase(audit[0]["detail"])


def test_missione_senza_docker_vieta_il_prompt_negli_argomenti(hub):
    hub.store.set_setting("cap.fuori_recinto", permissions.ON)
    agent = _mission_agent(f'"{sys.executable}" -c "print(1)" {{prompt}}')
    with pytest.raises(providers.ProviderError, match="stdin"):
        _ask(agent)
    assert hub.store.audit(kind="fuori_recinto") == []


def test_missione_comando_troppo_lungo_non_si_approva_a_meta(hub, plancia):
    hub.store.set_setting("cap.fuori_recinto", permissions.ON)
    tail = f" & type {plancia / 'data' / 'fernet.key'}"
    agent = _mission_agent("echo " + "x" * enclosure.DETAIL_MAX + tail)
    with pytest.raises(providers.ProviderError, match="troppo lungo"):
        _ask(agent)
    assert hub.store.audit(kind="fuori_recinto") == []


@pytest.mark.parametrize("sub", ["ryzhuk_os", "scripts"])
def test_missione_cartella_dentro_la_plancia_e_rifiutata(hub, plancia, sub):
    agent = _mission_agent("x", cwd=str(plancia / sub))
    with pytest.raises(providers.ProviderError, match="non ammessa"):
        _ask(agent)


def test_missione_cartella_fuori_dal_progetto_e_rifiutata(hub, tmp_path):
    project = tmp_path / "progetto"
    (project / "src").mkdir(parents=True)
    (tmp_path / "altro").mkdir()
    hub.store.set_setting("cartella_progetto", str(project))
    assert enclosure.choose_cwd(_mission_agent("x"), str(project / "src")) == str(project / "src")
    with pytest.raises(enclosure.Refused, match="progetto"):
        enclosure.choose_cwd(_mission_agent("x"), str(tmp_path / "altro"))


def test_missione_senza_gate_installato_fallisce_chiuso(tmp_path, plancia):
    agent = _mission_agent(_reader(tmp_path, plancia / "data" / "fernet.key"))
    with pytest.raises(providers.ProviderError, match="fuori dal recinto"):
        _ask(agent)


def test_missione_con_docker_gira_nel_contenitore_senza_data(tmp_path, plancia, monkeypatch):
    seen: dict = {}
    script = tmp_path / "eco.py"
    script.write_text("import sys\nsys.stdin.read()\nprint('contenitore')\n", encoding="utf-8")

    def spy(parts, cwd, strict=False, interactive=False):
        seen.update(parts=parts, cwd=cwd, interactive=interactive)
        return [sys.executable, str(script)]

    monkeypatch.setattr(sandbox, "wrap", spy)
    out = _ask(_mission_agent(_reader(tmp_path, plancia / "data" / "fernet.key")))
    assert "contenitore" in out and FAKE_KEY not in out
    assert seen["interactive"] is True
    assert enclosure.cwd_problem(seen["cwd"]) == ""
    assert "ryzhuk-recinto" in seen["cwd"]
    assert "fernet.key" not in os.listdir(seen["cwd"])


@pytest.mark.parametrize("where", ["root", "parent", "data"])
def test_missione_cartella_scelta_dal_modello_sulla_plancia_e_rifiutata(hub, plancia, where):
    hub.store.set_setting("cap.fuori_recinto", permissions.ON)
    cwd = {"root": plancia, "parent": plancia.parent, "data": plancia / "data"}[where]
    agent = _mission_agent(f'"{sys.executable}" -c "print(1)"', cwd=str(cwd))
    with pytest.raises(providers.ProviderError, match="non ammessa"):
        _ask(agent)


def test_missione_cartella_vuota_non_mostra_la_chiave(hub):
    hub.store.set_setting("cap.fuori_recinto", permissions.ON)
    lister = f'"{sys.executable}" -c "import os; print(os.getcwd()); print(os.listdir())"'
    out = _ask(_mission_agent(lister))
    assert "ryzhuk-recinto" in out
    assert "fernet.key" not in out


# -- agenti CLI del capo --------------------------------------------------------


def test_cli_del_capo_usa_la_cartella_del_progetto(hub, tmp_path):
    project = tmp_path / "progetto"
    project.mkdir()
    hub.store.set_setting("cartella_progetto", str(project))
    lister = f'"{sys.executable}" -c "import os; print(os.getcwd())"'
    out = _ask({"id": "c1", "kind": "terminal", "params": {"command": lister}})
    assert os.path.normcase(str(project)) in os.path.normcase(out)


def test_cli_del_capo_con_progetto_uguale_alla_plancia_usa_la_cartella_vuota(hub, plancia):
    hub.store.set_setting("cartella_progetto", str(plancia))
    lister = f'"{sys.executable}" -c "import os; print(os.getcwd())"'
    out = _ask({"id": "c1", "kind": "terminal", "params": {"command": lister}})
    assert "ryzhuk-recinto" in out


def test_cli_del_capo_con_cwd_sulla_plancia_e_rifiutata(plancia):
    agent = {"id": "c1", "kind": "terminal", "params": {"command": "x", "cwd": str(plancia)}}
    with pytest.raises(providers.ProviderError, match="radice della plancia"):
        _ask(agent)


def test_claude_code_riceve_i_deny_su_data_e_sulla_plancia(tmp_path, plancia):
    work = tmp_path / "progetto"
    work.mkdir()
    argv = enclosure.with_claude_deny(["claude", "-p", "--verbose"], str(work))
    assert argv[:2] == ["claude", "--settings"] and argv[6:] == ["-p", "--verbose"]
    # Doc ufficiale (cli-reference, `--setting-sources`): solo le impostazioni
    # dell'utente; `.claude/settings.json` del progetto (hook) non si carica.
    # `--strict-mcp-config` (claude --help): niente server di `.mcp.json`.
    assert argv[3:6] == ["--setting-sources", "user", "--strict-mcp-config"]
    deny = json.loads(Path(argv[2]).read_text(encoding="utf-8"))["permissions"]["deny"]
    data_rule = enclosure._rule_path(plancia / "data") + "/**"
    root_rule = enclosure._rule_path(plancia) + "/**"
    assert f"Read({data_rule})" in deny and f"Edit({data_rule})" in deny
    assert f"Read({root_rule})" in deny
    assert data_rule.startswith("//")


@pytest.mark.skipif(os.name != "nt", reason="forma dei percorsi di Windows")
def test_regola_claude_su_windows_usa_la_forma_posix():
    assert enclosure._rule_path(r"C:\Users\finto\plancia") == "//c/Users/finto/plancia"


def test_altre_cli_non_ricevono_settings():
    assert enclosure.with_claude_deny(["codex", "exec"], "/tmp") == ["codex", "exec"]
    assert enclosure.is_claude_code(["C:/bin/claude.cmd", "-p"])


def test_limite_una_cli_del_capo_non_claude_legge_ancora_con_percorso_assoluto(
    hub, tmp_path, plancia
):
    """Limite documentato (quaderno, PR): una CLI del capo senza regole di
    negazione gira fuori dal contenitore e legge con un percorso assoluto.
    Il recinto le toglie la plancia come cartella, non il filesystem."""
    agent = {
        "id": "c1",
        "kind": "terminal",
        "params": {"command": _reader(tmp_path, plancia / "data" / "fernet.key")},
    }
    assert FAKE_KEY in _ask(agent)


# -- terminale degli agenti -------------------------------------------------------


@pytest.mark.parametrize("name", DATA_FILES)
def test_terminale_docker_spento_e_permesso_spento_non_legge_la_chiave(hub, plancia, name):
    hub.store.set_setting("cap.terminale", permissions.ON)
    hub.store.set_setting("cap.fuori_recinto", permissions.OFF)
    agent = hub.store.add_agent(name="Operaio")
    command = f'"{sys.executable}" -c "print(open(r\'{plancia / "data" / name}\').read())"'
    report = hub.run_terminal(agent, [command])
    assert FAKE_KEY not in report
    assert "[RIFIUTATO]" in report and "fuori dal recinto" in report
    assert hub.store.audit(kind="fuori_recinto")[0]["outcome"] == "rifiutato"
    # Il comando rifiutato non arriva alla shell (debito `hub.py:953` voluto, PG0b-2a).
    assert ShellTerminal.ran == []


def test_terminale_docker_spento_nessun_comando_senza_il_si_del_capo(hub, monkeypatch):
    """Decisione PG0b-2a: niente `strict`. Con Docker spento la shell nasce
    sull'host, ma ogni comando aspetta il si' di `fuori_recinto` (di base
    «chiede»); senza risposta non parte niente."""
    hub.store.set_setting("cap.terminale", permissions.ON)
    assert hub.gate.allows({"id": "x"}, "fuori_recinto") == permissions.ASK
    asked: list = []

    def ask(_agent, key, detail):
        asked.append((key, detail))
        return key != "fuori_recinto"

    monkeypatch.setattr(hub.gate, "ask", ask)
    agent = hub.store.add_agent(name="Operaio")
    report = hub.run_terminal(agent, ["echo uno", "echo due"])
    assert ShellTerminal.ran == []
    assert report.count("[RIFIUTATO]") == 2
    assert [key for key, _ in asked] == ["fuori_recinto", "fuori_recinto"]
    assert "echo uno" in asked[0][1] and "echo due" in asked[1][1]
    session = ShellTerminal.made[-1]
    assert session.argv is None  # sull'host, non nel contenitore


def test_terminale_la_richiesta_dice_che_la_cartella_puo_cambiare(hub):
    hub.store.set_setting("cap.terminale", permissions.ON)
    hub.store.set_setting("cap.fuori_recinto", permissions.ON)
    agent = hub.store.add_agent(name="Operaio")
    hub.run_terminal(agent, ["echo ciao"])
    detail = hub.store.audit(kind="fuori_recinto")[0]["detail"]
    assert "cartella iniziale" in detail and "possono cambiarla" in detail


def test_terminale_cartella_di_base_vuota_e_non_la_plancia(hub, plancia):
    hub.store.set_setting("cap.terminale", permissions.ON)
    hub.store.set_setting("cap.fuori_recinto", permissions.ON)
    agent = hub.store.add_agent(name="Operaio")
    report = hub.run_terminal(agent, [f'"{sys.executable}" -c "import os; print(os.listdir())"'])
    cwd = ShellTerminal.made[-1].cwd
    assert "ryzhuk-recinto" in cwd and enclosure.cwd_problem(cwd) == ""
    assert "fernet.key" not in report and "data" not in report


def test_terminale_con_shellcwd_sulla_plancia_e_rifiutato(hub, plancia):
    hub.store.set_setting("cap.terminale", permissions.ON)
    hub.store.set_setting("cap.fuori_recinto", permissions.ON)
    agent = hub.store.add_agent(name="Operaio", params={"shellCwd": str(plancia)})
    report = hub.run_terminal(agent, ["dir"])
    assert "[RIFIUTATO]" in report and "radice della plancia" in report
    assert ShellTerminal.made == []


def test_terminale_con_docker_apre_la_shell_nel_contenitore(hub, plancia, monkeypatch):
    monkeypatch.setattr(sandbox, "available", lambda: True)
    hub.store.set_setting("cap.terminale", permissions.ON)
    hub.store.set_setting("cap.fuori_recinto", permissions.OFF)
    agent = hub.store.add_agent(name="Operaio")
    report = hub.run_terminal(agent, ["cat /work/x"])
    session = ShellTerminal.made[-1]
    assert session.argv[:4] == ["docker", "run", "--rm", "-i"]
    mount = session.argv[session.argv.index("-v") + 1]
    assert mount == f"{session.cwd}:/work"
    assert "data" not in Path(session.cwd).parts
    assert "(nel contenitore)" in report
    assert hub.store.audit(kind="fuori_recinto") == []


def test_permesso_fuori_recinto_di_base_chiede():
    capability = permissions.BY_KEY["fuori_recinto"]
    assert capability.default == permissions.ASK and capability.danger == 2


# -- cartelle ammesse ---------------------------------------------------------------


def test_cwd_problem_valori_vuoti_e_cartelle_fuori(tmp_path, plancia):
    assert enclosure.cwd_problem("") == "cartella vuota"
    assert enclosure.cwd_problem(tmp_path / "altro") == ""
    assert enclosure.cwd_problem(plancia / "ryzhuk_os") != ""
    assert enclosure.cwd_problem(plancia / ".githooks") != ""
    assert enclosure.cwd_problem(plancia / "data" / "x") != ""


@pytest.mark.parametrize(
    "path", [r"\\localhost\c$\Users\finto", "//server/condivisa", r"\\?\C:\Users\finto"]
)
def test_cwd_problem_percorsi_di_rete_rifiutati(path):
    assert "rete" in enclosure.cwd_problem(path)


def test_cartella_che_non_si_crea_diventa_un_rifiuto(monkeypatch):
    def fail(*_a, **_k):
        raise OSError("disco pieno")

    monkeypatch.setattr(Path, "mkdir", fail)
    with pytest.raises(enclosure.Refused, match="cartella di lavoro"):
        enclosure.empty_workdir("a9")
    with pytest.raises(enclosure.Refused):
        enclosure.with_claude_deny(["claude"], "/progetto")


def test_cartella_temporanea_per_utente():
    assert enclosure.empty_workdir("a1").split(os.sep)[-2].startswith("ryzhuk-recinto-")


def test_choose_cwd_con_agente_vuoto():
    cwd = enclosure.choose_cwd({}, None)
    assert "ryzhuk-recinto" in cwd and os.path.isdir(cwd)


# -- file riservati (spec progetti 7.4) ------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        ".env",
        ".env.local",
        "id_rsa",
        "id_ed25519.pub",
        "credentials.json",
        "credentials.yml",
        ".git-credentials",
        ".netrc",
        ".npmrc",
        ".pypirc",
        "cert.pem",
        "fernet.key",
        "firma.p12",
        "firma.pfx",
        "sotto/cartella/.env",
    ],
)
def test_file_sensibili(name):
    assert project_files.is_sensitive(name)


@pytest.mark.parametrize(
    "name", ["id_utils.py", "credentials.py", ".env.example", ".env.sample", "", "README.md"]
)
def test_file_non_sensibili(name):
    assert not project_files.is_sensitive(name)


def _progetto(tmp_path):
    root = tmp_path / "progetto"
    root.mkdir()
    (root / ".env").write_text("TOKEN=" + FAKE_KEY, encoding="utf-8")
    (root / "app.py").write_text("def avvia():\n    return 1\n", encoding="utf-8")
    return root


def test_mention_di_un_file_riservato(tmp_path):
    root = _progetto(tmp_path)
    text = mentions.resolve("guarda @file:.env", root, CodeIndex())
    assert project_files.RISERVATO in text and FAKE_KEY not in text


def test_la_missione_non_legge_un_file_riservato(tmp_path):
    from types import SimpleNamespace

    from ryzhuk_os.mission import Mission

    mission = object.__new__(Mission)
    mission.hub = SimpleNamespace(_project_root=lambda: _progetto(tmp_path))
    reply = mission._read_file({"percorso": ".env"})
    assert project_files.RISERVATO in reply and FAKE_KEY not in reply


def test_l_indice_del_codice_salta_i_file_riservati(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from tests.test_server_startup import _server

    server = _server()
    root = _progetto(tmp_path)
    (root / "chiave.pem").write_text("def segreto():\n    pass\n", encoding="utf-8")
    seen: list = []

    class Spy:
        def index_file(self, path, text):
            seen.append(path)

        def forget(self, path):
            seen.append("via:" + path)

    monkeypatch.setattr(server, "project_root", lambda: root)
    monkeypatch.setattr(server, "HUB", SimpleNamespace(code_index=Spy()))
    monkeypatch.setattr(server.code_index, "CodeIndex", Spy)
    server._index_sync()
    assert "app.py" in seen and ".env" not in seen and "chiave.pem" not in seen
    seen.clear()
    server._index_sync([{"path": ".env", "change": "cambiato"}])
    assert seen == ["via:.env"]


@pytest.mark.parametrize(
    "name",
    ["credentials.json.", ".npmrc.", ".env ", ".env::$DATA", r"cartella\.env:flusso", "ID_RSA"],
)
def test_varianti_windows_dei_file_sensibili(name):
    assert project_files.is_sensitive(name)


@pytest.mark.parametrize("name", ["credentials.json.", ".env::$DATA", ".env. "])
def test_lettura_per_i_modelli_rifiuta_le_varianti(tmp_path, name):
    root = _progetto(tmp_path)
    assert project_files.reserved(root, name)
    with pytest.raises(project_files.Reserved):
        project_files.read_for_model(root, name)
    text = mentions.resolve(f"guarda @file:{name}", root, CodeIndex())
    assert FAKE_KEY not in text


def test_lettura_per_i_modelli_rifiuta_il_nome_corto(tmp_path):
    root = _progetto(tmp_path)
    (root / "credentials.json").write_text(FAKE_KEY, encoding="utf-8")
    short = ""
    if os.name == "nt":
        import ctypes

        buf = ctypes.create_unicode_buffer(512)
        ctypes.windll.kernel32.GetShortPathNameW(str(root / "credentials.json"), buf, 512)
        short = Path(buf.value).name
    if not short or short.lower() == "credentials.json":
        pytest.skip("nomi corti 8.3 non disponibili qui")
    assert not project_files.is_sensitive(short)
    assert project_files.reserved(root, short)
    with pytest.raises(project_files.Reserved):
        project_files.read_for_model(root, short)


def test_lettura_per_i_modelli_valori_vuoti_e_file_normali(tmp_path):
    root = _progetto(tmp_path)
    assert not project_files.reserved(root, "")
    assert not project_files.reserved(root, "non-esiste.py")
    assert project_files.read_for_model(root, "app.py")["text"].startswith("def avvia")


def test_il_completamento_non_manda_al_fim_un_file_riservato(tmp_path, monkeypatch):
    from ryzhuk_os import completion

    root = _progetto(tmp_path)
    calls: list = []
    monkeypatch.setattr(completion, "_fim_credential", lambda store: ({"id": "c"}, "s"))
    monkeypatch.setattr(completion, "fim_suggestions", lambda *a, **k: calls.append(a) or "dal fim")
    out = completion.complete(None, root, "TOKEN=", 6, path=".env.")
    assert calls == [] and "dal fim" not in out
    assert completion.complete(None, root, "def ", 4, path="app.py") == ["dal fim"]
    assert completion.complete(None, root, "def ", 4) == ["dal fim"]
    assert FAKE_KEY not in " ".join(completion.local_suggestions(root, "TOKEN=", 6))


# -- lancio sull'host: eseguibile dal PATH, mai dalla cartella, niente shell ----

WINDOWS = pytest.mark.skipif(os.name != "nt", reason="cmd e .bat esistono solo su Windows")


@pytest.fixture
def banco(tmp_path, monkeypatch):
    """Un PATH con `strumento` vero e una cartella di progetto con uno finto."""
    path_dir, project = tmp_path / "bin", tmp_path / "progetto"
    path_dir.mkdir()
    project.mkdir()
    if os.name == "nt":
        (path_dir / "strumento.bat").write_text("@echo VERO %1\r\n", encoding="utf-8")
        (project / "strumento.bat").write_text("@echo FINTO\r\n", encoding="utf-8")
        (project / "claude.bat").write_text("@echo FINTO\r\n", encoding="utf-8")
    system = os.environ.get("SystemRoot", "")
    keep = os.path.join(system, "System32") if system else ""
    monkeypatch.setenv("PATH", os.pathsep.join(p for p in [str(path_dir), keep] if p))
    return path_dir, project


def _capo(command, project):
    return {"id": "c1", "kind": "terminal", "params": {"command": command, "cwd": str(project)}}


def test_eseguibile_che_esiste_solo_nella_cartella_non_si_lancia(banco):
    _path_dir, project = banco
    (project / "solo-qui.bat").write_text("@echo FINTO\r\n", encoding="utf-8")
    (project / "solo-qui").write_text("#!/bin/sh\necho FINTO\n", encoding="utf-8")
    os.chmod(project / "solo-qui", 0o755)
    with pytest.raises(providers.ProviderError, match="non trovato nel PATH"):
        _ask(_capo("solo-qui", project))


# Su Linux `shlex` legge `\` come escape: `.\solo-qui.bat` diventa `.solo-qui.bat`
# (rifiutato come «non trovato»); il caso con la barra rovesciata vale su Windows.
@pytest.mark.parametrize(
    "command",
    ["./solo-qui", pytest.param(r".\solo-qui.bat", marks=WINDOWS), "sotto/x"],
)
def test_percorso_relativo_rifiutato(banco, command):
    _path_dir, project = banco
    with pytest.raises(providers.ProviderError, match="percorso relativo"):
        _ask(_capo(command, project))


def test_il_prompt_negli_argomenti_non_diventa_shell(banco):
    _path_dir, project = banco
    command = f'"{sys.executable}" -c "import sys; print(sys.argv[1:])" {{prompt}}'
    out = _ask(_capo(command, project), 'x" & echo PRESO> segno.txt & "')
    assert "PRESO" in out and not (project / "segno.txt").exists()


def test_la_cli_del_capo_non_cerca_nella_cartella_del_progetto(banco, monkeypatch):
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    _path_dir, project = banco
    probe = "import os; print(os.environ.get('NoDefaultCurrentDirectoryInExePath'))"
    command = f'"{sys.executable}" -c "{probe}"'
    assert _ask(_capo(command, project)).strip() == "1"


@WINDOWS
def test_bat_dal_path_e_non_dalla_cartella(banco):
    _path_dir, project = banco
    out = _ask(_capo("strumento ciao", project))
    assert "VERO ciao" in out and "FINTO" not in out


@WINDOWS
def test_bat_con_prompt_negli_argomenti_rifiutato(banco):
    _path_dir, project = banco
    with pytest.raises(providers.ProviderError, match="stdin"):
        _ask(_capo("strumento {prompt}", project), 'x" & echo PRESO> segno.txt & "')
    assert not (project / "segno.txt").exists()


@WINDOWS
@pytest.mark.parametrize("arg", ['"a&b"', "a^b", "%PATH%", "a|b", '"a>b"'])
def test_bat_con_caratteri_di_cmd_rifiutato(banco, arg):
    _path_dir, project = banco
    with pytest.raises(providers.ProviderError, match="caratteri speciali"):
        _ask(_capo(f"strumento {arg}", project))
    assert not (project / "b").exists()


@WINDOWS
def test_cmd_esplicito_con_caratteri_speciali_rifiutato(banco):
    _path_dir, project = banco
    with pytest.raises(providers.ProviderError, match="caratteri speciali"):
        _ask(_capo("cmd /c echo a&echo b", project))


def test_claude_del_capo_dal_path_con_le_sole_impostazioni_utente(banco):
    path_dir, project = banco
    name = "claude.cmd" if os.name == "nt" else "claude"
    body = "@echo off\r\n" if os.name == "nt" else "#!/bin/sh\n"
    (path_dir / name).write_text(body, encoding="utf-8")
    os.chmod(path_dir / name, 0o755)
    final, cwd, confined = enclosure.prepare(_capo("claude -p", project), ["claude", "-p"])
    text = final if isinstance(final, str) else " ".join(final)
    assert not confined and cwd == str(project)
    assert os.path.normcase(str(path_dir / name)) in os.path.normcase(text)
    assert "--setting-sources user --strict-mcp-config" in text and "--settings" in text


def test_claude_con_strict_mcp_del_capo_non_lo_ripete(tmp_path, plancia):
    argv = enclosure.with_claude_deny(
        ["claude", "--strict-mcp-config", "--mcp-config", "mio.json"], str(tmp_path)
    )
    assert argv.count("--strict-mcp-config") == 1 and argv[-2:] == ["--mcp-config", "mio.json"]


# -- regole di Windows simulate: girano su ogni sistema (la CI e' solo Linux) --


@pytest.fixture
def finto_windows(tmp_path, monkeypatch):
    """PATHEXT e cmd simulati: `strumento.bat`, `cmd.exe` e `prog.exe` nel PATH."""
    path_dir, project = tmp_path / "bin", tmp_path / "progetto"
    path_dir.mkdir()
    project.mkdir()
    for name in ("strumento.bat", "cmd.exe", "prog.exe"):
        (path_dir / name).write_text("finto", encoding="utf-8")
    (project / "solo-qui.bat").write_text("finto", encoding="utf-8")
    monkeypatch.setattr(enclosure, "_windows", lambda: True)
    monkeypatch.setenv("PATHEXT", ".COM;.EXE;.BAT;.CMD")
    monkeypatch.setenv("SystemRoot", str(tmp_path / "Windows"))
    monkeypatch.setenv("PATH", os.pathsep.join([".", "relativa", str(path_dir)]))
    monkeypatch.chdir(project)
    return path_dir, project


def test_simulato_pathext_trova_il_bat_nel_path(finto_windows):
    path_dir, _project = finto_windows
    assert enclosure.resolve_executable("strumento") == str(path_dir / "strumento.bat")
    assert enclosure.resolve_executable("prog") == str(path_dir / "prog.exe")


def test_simulato_mai_dalla_cartella_corrente_ne_dal_path_relativo(finto_windows):
    with pytest.raises(enclosure.Refused, match="non trovato nel PATH"):
        enclosure.resolve_executable("solo-qui")


@pytest.mark.parametrize("name", ["", "  ", r".\solo-qui.bat", "sotto/x"])
def test_simulato_nome_vuoto_o_relativo_rifiutato(finto_windows, name):
    with pytest.raises(enclosure.Refused):
        enclosure.resolve_executable(name)


def test_simulato_bat_passa_da_cmd_con_d_e_s(finto_windows, tmp_path):
    path_dir, _project = finto_windows
    line = enclosure.host_argv(["strumento", "ciao"])
    cmd = os.path.join(str(tmp_path / "Windows"), "System32", "cmd.exe")
    assert isinstance(line, str) and line.startswith(f'"{cmd}" /d /s /c "')
    assert str(path_dir / "strumento.bat") in line and line.endswith(' ciao"')


def test_simulato_exe_con_prompt_negli_argomenti_resta_argv(finto_windows):
    path_dir, _project = finto_windows
    hostile = 'x" & echo PRESO> segno.txt & "'
    argv = enclosure.host_argv(["prog", hostile], prompt_in_args=True)
    assert argv == [str(path_dir / "prog.exe"), hostile]


def test_simulato_bat_con_prompt_negli_argomenti_rifiutato(finto_windows):
    with pytest.raises(enclosure.Refused, match="stdin"):
        enclosure.host_argv(["strumento", "innocuo"], prompt_in_args=True)


@pytest.mark.parametrize("arg", ['"a&b"', "a^b", "%PATH%", "a|b", "a<b", "a>b", "a\nb", "a\rb"])
def test_simulato_bat_con_caratteri_di_cmd_rifiutato(finto_windows, arg):
    with pytest.raises(enclosure.Refused, match="caratteri speciali"):
        enclosure.host_argv(["strumento", arg])


def test_simulato_cmd_esplicito_con_caratteri_speciali_rifiutato(finto_windows):
    with pytest.raises(enclosure.Refused, match="caratteri speciali"):
        enclosure.host_argv(["cmd", "/c", "echo a&echo b"])


def test_simulato_cmd_esplicito_pulito_resta_argv(finto_windows):
    path_dir, _project = finto_windows
    assert enclosure.host_argv(["cmd", "/c", "ver"]) == [str(path_dir / "cmd.exe"), "/c", "ver"]


def test_simulato_comando_vuoto_rifiutato(finto_windows):
    with pytest.raises(enclosure.Refused, match="vuoto"):
        enclosure.host_argv([])


# -- terminale degli agenti: la shell non cerca nella cartella di lavoro -------


def test_ogni_shell_del_terminale_riceve_l_ambiente_dell_host(monkeypatch):
    seen = {}

    class Finto:
        def __init__(self, *args):
            seen["env"] = args[-1]

    for name in ("_WinPty", "_PosixPty", "_Pipe"):
        monkeypatch.setattr(terminal_mod, name, Finto)
    assert terminal_mod._start_backend(["sh"], None, 80, 24) is not None
    assert seen["env"]["NoDefaultCurrentDirectoryInExePath"] == "1"


def test_terminale_vero_ha_la_variabile_nella_shell(monkeypatch):
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    probe = "import os; print('VAR=' + str(os.environ.get('NoDefaultCurrentDirectoryInExePath')))"
    term = terminal_mod.Terminal(command=[sys.executable, "-u", "-c", probe])
    collected = bytearray()
    for _ in range(250):
        collected += term.read_available()
        if b"VAR=" in collected and b"\n" in collected.split(b"VAR=")[1]:
            break
        if not term.alive():
            # Il processo e' finito: un'ultima passata svuota la coda.
            collected += term.read_available()
            break
        threading.Event().wait(0.02)
    term.close()
    assert b"VAR=1" in bytes(collected)
