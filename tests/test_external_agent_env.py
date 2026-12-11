"""S16a, criteri 2 e 3 e righe 2, 3 e 5 della tabella della privacy: la CLI esterna riceve un
ambiente esplicito e minimo (nessuna chiave altrui, solo la variabile attesa), il prompt arriva
su stdin e mai negli argomenti, l'eseguibile non si cerca mai nella cartella di lavoro e il freno
ferma l'avvio prima che il processo parta.

Solo CLI finte (uno script Python con il nome della CLI), nessuna rete, nessun dato reale.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

import pytest

from ryzhuk_os import enclosure, external_agent_driver, external_agent_env, providers, sandbox
from ryzhuk_os.contracts.external_agent import ExternalAgentRun, ExternalCli
from ryzhuk_os.gate import Gate
from ryzhuk_os.store import Store

CHIAVI_ALTRUI = {
    "ANTHROPIC_API_KEY": "sk-ant-finta-0000000000000000000000",
    "OPENAI_API_KEY": "sk-finta-openai-000000000000000000000",
    "GEMINI_API_KEY": "AIzaFINTA00000000000000000000000000000",
    "GITHUB_TOKEN": "ghp_FINTO000000000000000000000000000000",
    "AWS_SECRET_ACCESS_KEY": "finta/aws/0000000000000000000000000",
    "RYZHUK_TOKEN": "token-finto-della-plancia",
}
SEGRETO = "sk-finta-dal-vault-1111111111111111111111"
PROMPT = "Scrivi il riassunto del file README senza toccare altro, grazie mille."


def corsa(**cambi) -> ExternalAgentRun:
    dati = dict(
        run_id="run-1",
        cli="codex",
        access_mode="api_key",
        provider="openai",
        cost_counter="ccusage",
        worktree="/finto/worktree",
        budget_usd=0.5,
    )
    dati.update(cambi)
    return ExternalAgentRun(**dati)


def base_finta(**extra) -> dict:
    return {
        "PATH": os.pathsep.join(["/usr/bin", "/bin"]),
        "HOME": "/home/finto",
        "LANG": "it_IT.UTF-8",
        **CHIAVI_ALTRUI,
        **extra,
    }


# -- ambiente -----------------------------------------------------------------


def test_chiave_api_solo_la_variabile_attesa(monkeypatch):
    monkeypatch.setattr(enclosure, "_windows", lambda: False)
    env = external_agent_env.environment(corsa(), SEGRETO, base=base_finta())
    assert env["OPENAI_API_KEY"] == SEGRETO
    for nome in CHIAVI_ALTRUI:
        if nome != "OPENAI_API_KEY":
            assert nome not in env
    assert set(env) <= external_agent_env.ALLOWED_VARIABLES | {"OPENAI_API_KEY"}
    assert env["HOME"] == "/home/finto" and env["NoDefaultCurrentDirectoryInExePath"] == "1"
    assert SEGRETO not in json.dumps({k: v for k, v in env.items() if k != "OPENAI_API_KEY"})


def test_abbonamento_nessuna_chiave_neppure_quella_del_capo(monkeypatch):
    monkeypatch.setattr(enclosure, "_windows", lambda: False)
    run = corsa(access_mode="subscription", cost_counter="none", budget_usd=0)
    env = external_agent_env.environment(run, base=base_finta())
    assert not set(CHIAVI_ALTRUI) & set(env)
    with pytest.raises(external_agent_env.Refused, match="abbonamento"):
        external_agent_env.environment(run, SEGRETO, base=base_finta())


def test_chiave_api_senza_segreto_rifiutata(monkeypatch):
    monkeypatch.setattr(enclosure, "_windows", lambda: False)
    for vuoto in ("", "   ", None):
        with pytest.raises(external_agent_env.Refused, match="chiave"):
            external_agent_env.environment(corsa(), vuoto, base=base_finta())


def test_valori_vuoti_non_rompono(monkeypatch):
    monkeypatch.setattr(enclosure, "_windows", lambda: False)
    run = corsa(access_mode="subscription", cost_counter="none", budget_usd=0)
    assert external_agent_env.environment(run, base={}) == {
        "NoDefaultCurrentDirectoryInExePath": "1"
    }
    assert external_agent_env.environment(run, base={"PATH": "", "HOME": ""})["PATH"] == ""


def test_windows_nomi_senza_maiuscole(monkeypatch):
    monkeypatch.setattr(enclosure, "_windows", lambda: True)
    base = {
        "Path": r"C:\Windows\System32",
        "SystemRoot": r"C:\Windows",
        "openai_api_key": "sk-minuscola-000000000000000000000",
        "Anthropic_Api_Key": "sk-ant-mista-00000000000000000000",
    }
    run = corsa(access_mode="subscription", cost_counter="none", budget_usd=0, worktree=r"C:\wt")
    env = external_agent_env.environment(run, base=base)
    assert env["PATH"] == r"C:\Windows\System32" and env["SYSTEMROOT"] == r"C:\Windows"
    assert {k.upper() for k in env if k != "NoDefaultCurrentDirectoryInExePath"} == set(env) - {
        "NoDefaultCurrentDirectoryInExePath"
    }
    assert not any("API_KEY" in k.upper() for k in env)
    # con la chiave: solo il segreto del vault, mai quello minuscolo dell'ambiente
    env = external_agent_env.environment(corsa(worktree=r"C:\wt"), SEGRETO, base=base)
    assert env["OPENAI_API_KEY"] == SEGRETO
    assert "sk-minuscola" not in json.dumps(env)


def test_linux_nomi_minuscoli_non_passano(monkeypatch):
    monkeypatch.setattr(enclosure, "_windows", lambda: False)
    run = corsa(access_mode="subscription", cost_counter="none", budget_usd=0)
    env = external_agent_env.environment(run, base={"path": "/x", "PATH": "/usr/bin"})
    assert "path" not in env and env["PATH"] == "/usr/bin"


def test_path_senza_cartelle_relative_ne_del_worktree(tmp_path, monkeypatch):
    # cartelle vere del sistema che esegue il test: il modo segue il sistema
    monkeypatch.setattr(enclosure, "_windows", lambda: os.name == "nt")
    worktree = tmp_path / "wt"
    (worktree / "bin").mkdir(parents=True)
    buona = tmp_path / "bin"
    buona.mkdir()
    path = os.pathsep.join([".", "relativa", str(worktree), str(worktree / "bin"), str(buona)])
    run = corsa(
        access_mode="subscription", cost_counter="none", budget_usd=0, worktree=str(worktree)
    )
    env = external_agent_env.environment(run, base={"PATH": path})
    assert env["PATH"] == str(buona)


# -- argomenti ----------------------------------------------------------------


@pytest.mark.parametrize(
    "argv",
    [
        ["codex", "exec", PROMPT],
        ["codex", "exec", "--prompt=" + PROMPT],
        ["codex", "--key", SEGRETO],
        ["codex", "--key=" + SEGRETO],
        ["claude", "--token", "ghp_ALTRO0000000000000000000000000000000"],
        ["gemini", "--api-key", "AIza" + "ALTRA" + "0" * 30],
    ],
)
def test_argomenti_con_prompt_o_chiavi_rifiutati(argv):
    assert external_agent_env.argv_problem(argv, PROMPT, (SEGRETO,))


@pytest.mark.parametrize(
    "argv",
    [
        ["claude", "-p", "--output-format", "stream-json", "--max-budget-usd", "0.5"],
        ["codex", "--sha256", "a" * 64, "--since", "2026-12-11T10:00:00Z"],
        ["codex", "--cd", r"C:\Users\finto\desk-organizer-project-files\x"],
        ["copilot", "-p", "--allow-tool", "shell(git status)"],
        ["claude", "--permission-prompt-tool", "mcp__ryzhuk__approve"],
        [],
    ],
)
def test_argomenti_legittimi_passano(argv):
    assert external_agent_env.argv_problem(argv, PROMPT, (SEGRETO, "")) == ""
    assert external_agent_env.argv_problem(argv, "", ()) == ""


@pytest.mark.parametrize(
    ("parts", "atteso"),
    [
        (["claude", "-p"], ExternalCli.CLAUDE_CODE),
        ([r"C:\bin\Claude.EXE"], ExternalCli.CLAUDE_CODE),
        (["/usr/bin/codex", "exec"], ExternalCli.CODEX),
        (["gemini.cmd"], ExternalCli.GEMINI_CLI),
        (["copilot", "-p"], ExternalCli.COPILOT_CLI),
        (["npx", "@openai/codex", "exec"], ExternalCli.CODEX),
        (["npx", "-y", "@google/gemini-cli"], ExternalCli.GEMINI_CLI),
        (
            ["node", r"C:\npm\node_modules\@anthropic-ai\claude-code\cli.js"],
            ExternalCli.CLAUDE_CODE,
        ),
        # dietro un lanciatore, anche dentro una stringa di shell
        (["npm", "exec", "@openai/codex"], ExternalCli.CODEX),
        (["npm", "exec", "--", "codex"], ExternalCli.CODEX),
        (["cmd", "/c", "claude"], ExternalCli.CLAUDE_CODE),
        (["wsl", "codex"], ExternalCli.CODEX),
        (["powershell", "-c", "gemini"], ExternalCli.GEMINI_CLI),
        (["pwsh.exe", "-NoProfile", "-Command", "& gemini -p"], ExternalCli.GEMINI_CLI),
        (["bash", "-lc", "claude -p"], ExternalCli.CLAUDE_CODE),
        (["bash", "-c", "cd /tmp/x && copilot -p"], ExternalCli.COPILOT_CLI),
        (["env", "FOO=1", "timeout", "10", "codex"], ExternalCli.CODEX),
        (["node", r"C:\npm\bin\codex.js"], ExternalCli.CODEX),
        # opzioni con valore dopo un lanciatore
        (["env", "-u", "X", "claude"], ExternalCli.CLAUDE_CODE),
        (["wsl", "-d", "Ubuntu", "codex"], ExternalCli.CODEX),
        (["sudo", "-u", "u", "claude"], ExternalCli.CLAUDE_CODE),
        (["timeout", "-s", "KILL", "5", "codex"], ExternalCli.CODEX),
        (["cmd", "/s", "/c", "claude -p"], ExternalCli.CLAUDE_CODE),
        # percorso tra virgolette dentro la stringa della shell (LOW di S16a)
        (["cmd", "/c", r'"C:\Program Files\nodejs\claude.cmd" -p'], ExternalCli.CLAUDE_CODE),
        (
            ["cmd", "/s", "/c", r'""C:\Program Files\nodejs\claude.cmd" -p"'],
            ExternalCli.CLAUDE_CODE,
        ),
        (["bash", "-c", "'/opt/my tools/codex' exec"], ExternalCli.CODEX),
        ([r'"C:\Program Files\nodejs\gemini.cmd" -p'], ExternalCli.GEMINI_CLI),
        ([r'"C:\Program Files\nodejs\claude.cmd"', "-p"], ExternalCli.CLAUDE_CODE),
        (["cmd", "/c", r'cd "C:\x y" && "C:\Program Files\copilot.exe"'], ExternalCli.COPILOT_CLI),
        (["bash", "-c", "echo 'claude -p'"], None),
        (["cmd", "/c", r'"C:\Program Files\tool.exe" "codex"'], None),
        # comandi generici: il nome di una CLI fuori dalla posizione di comando non conta
        (["python", "-c", "print(1)"], None),
        (["git", "status"], None),
        (["claudette"], None),
        (["ls", "/opt/codex"], None),
        (["bash", "-c", "cat ~/codex/readme"], None),
        (["python", "tool.py", "codex-notes.txt"], None),
        (["aider", "--model", "codex-mini"], None),
        (["git", "commit", "-m", "aggiorna codex e claude"], None),
        ([r"C:\Users\finto\codex\tool.exe", "--gemini"], None),
        (["npx", "prettier", "codex.md"], None),
        (["sh", "-c", "echo claude"], None),
        (["git", "commit", "-m", "fix (codex)"], None),
        (["python", "-c", "x = 1; codex"], None),
        (["sudo", "ls", "/opt/codex"], None),
        (["npx", "prettier", "codex"], None),
        ([], None),
        ([""], None),
        (["   "], None),
    ],
)
def test_riconosce_le_cli_esterne(parts, atteso):
    assert external_agent_env.external_cli(parts) is atteso


@pytest.mark.parametrize(
    ("parts", "atteso"),
    [
        (["codex", "exec"], ""),
        ([r"C:\bin\Claude.EXE"], ""),
        (["npx", "@openai/codex"], "npx"),
        (["node", r"C:\npm\node_modules\@anthropic-ai\claude-code\cli.js"], "node"),
        (["cmd", "/c", "claude"], "cmd"),
        (["bash", "-lc", "claude -p"], "bash"),
        (["sudo", "-u", "u", "claude"], "sudo"),
        (["python", "-c", "print(1)"], ""),
        ([], ""),
    ],
)
def test_lanciatore_davanti_alla_cli(parts, atteso):
    assert external_agent_env.launcher(parts) == atteso


# -- eseguibile: mai dalla cartella corrente o dal worktree --------------------


@pytest.fixture
def finto_path(tmp_path, monkeypatch):
    """`codex` vero nel PATH, uno finto piantato nel worktree e nella cartella corrente."""
    vero, worktree, corrente = tmp_path / "bin", tmp_path / "wt", tmp_path / "qui"
    for cartella in (vero, worktree / "node_modules" / ".bin", corrente):
        cartella.mkdir(parents=True)
    monkeypatch.setattr(enclosure, "_windows", lambda: True)
    monkeypatch.setenv("PATHEXT", ".COM;.EXE;.BAT;.CMD")
    for cartella in (worktree, worktree / "node_modules" / ".bin", corrente):
        (cartella / "codex.bat").write_text("finto", encoding="utf-8")
    (vero / "codex.exe").write_text("vero", encoding="utf-8")
    monkeypatch.chdir(corrente)
    return vero, worktree, corrente


def test_eseguibile_piantato_nel_worktree_o_nella_cartella_ignorato(finto_path, monkeypatch):
    vero, worktree, corrente = finto_path
    # il PATH elenca per prime proprio le cartelle avvelenate, in forma assoluta
    path = [str(corrente), str(worktree), str(worktree / "node_modules" / ".bin"), str(vero)]
    monkeypatch.setenv("PATH", os.pathsep.join(path))
    assert external_agent_env.executable("codex", str(worktree)) == str(vero / "codex.exe")
    # maiuscole diverse nel PATH non aggirano l'esclusione (Windows non le distingue)
    if os.name == "nt":
        monkeypatch.setenv("PATH", os.pathsep.join([str(worktree).upper(), str(vero)]))
        assert external_agent_env.executable("codex", str(worktree)) == str(vero / "codex.exe")


def test_solo_eseguibili_piantati_rifiutato(finto_path, monkeypatch):
    _vero, worktree, corrente = finto_path
    monkeypatch.setenv("PATH", os.pathsep.join([".", str(corrente), str(worktree)]))
    with pytest.raises(enclosure.Refused, match="non trovato nel PATH"):
        external_agent_env.executable("codex", str(worktree))
    with pytest.raises(enclosure.Refused):
        external_agent_env.executable("", str(worktree))
    with pytest.raises(enclosure.Refused, match="relativo"):
        external_agent_env.executable(r".\codex.bat", str(worktree))


def test_eseguibile_assoluto_dentro_il_worktree_rifiutato(finto_path):
    _vero, worktree, _corrente = finto_path
    with pytest.raises(enclosure.Refused, match="worktree"):
        external_agent_env.executable(str(worktree / "codex.bat"), str(worktree))


# -- lancio vero con una CLI finta ---------------------------------------------


@pytest.fixture
def cli_finta(tmp_path, monkeypatch):
    """Una `codex` finta nel PATH: stampa argomenti, ambiente e stdin in JSON."""
    monkeypatch.setattr(enclosure, "ROOT", tmp_path / "plancia")
    monkeypatch.setattr(sandbox, "available", lambda: False)
    bin_dir, progetto = tmp_path / "bin", tmp_path / "progetto"
    bin_dir.mkdir()
    progetto.mkdir()
    corpo = tmp_path / "corpo.py"
    corpo.write_text(
        "import json, os, sys\n"
        "dati = sys.stdin.read()\n"
        "if 'ESCI' in dati:\n"
        "    sys.stderr.write('errore finto della cli')\n"
        "    sys.exit(3)\n"
        "open(os.path.join(os.getcwd(), 'partita.txt'), 'w').close()\n"
        "print(json.dumps({'argv': sys.argv[1:], 'env': dict(os.environ), 'stdin': dati}))\n",
        encoding="utf-8",
    )
    if os.name == "nt":
        (bin_dir / "codex.bat").write_text(
            f'@"{sys.executable}" "{corpo}" %*\r\n', encoding="utf-8"
        )
    else:
        lanciatore = bin_dir / "codex"
        lanciatore.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{corpo}" "$@"\n')
        lanciatore.chmod(0o755)
    keep = os.path.join(os.environ.get("SystemRoot", ""), "System32") if os.name == "nt" else ""
    monkeypatch.setenv(
        "PATH", os.pathsep.join(p for p in [str(bin_dir), keep, "/usr/bin", "/bin"] if p)
    )
    for nome, valore in CHIAVI_ALTRUI.items():
        monkeypatch.setenv(nome, valore)
    # S16b: la CLI esterna parte dal driver, con il pannello dei permessi e in una copia
    monkeypatch.setattr(enclosure, "_base", lambda: tmp_path / "recinto")
    pannello = Gate(Store(tmp_path / "archivio" / "hub.sqlite3"), lambda *_: None)
    enclosure.install()
    with external_agent_driver.working(pannello):
        yield progetto
    enclosure.install()


def _corri(command, progetto, testo=PROMPT):
    agent = {"id": "c1", "kind": "terminal", "params": {"command": command, "cwd": str(progetto)}}
    chunks: list = []
    providers.run(agent, SEGRETO, "", [{"role": "user", "content": testo}], chunks.append)
    return "".join(chunks)


def test_cli_finta_ambiente_minimo_e_prompt_su_stdin(cli_finta):
    uscita = json.loads(_corri("codex exec --json", cli_finta).strip().splitlines()[-1])
    assert uscita["argv"] == ["exec", "--json"]
    assert PROMPT in uscita["stdin"]
    assert not any(PROMPT in a for a in uscita["argv"])
    ambiente = {k for k in uscita["env"] if not k.startswith("=")}
    # la shell del lanciatore aggiunge le sue (cmd.exe PROMPT, /bin/sh PWD e simili) e noi
    # NoDefaultCurrentDirectoryInExePath; nient'altro oltre la lista ammessa
    di_shell = {"PROMPT", "PWD", "OLDPWD", "SHLVL", "_"}
    ammesse = {n.upper() for n in external_agent_env.ALLOWED_VARIABLES} | di_shell
    ammesse.add("NoDefaultCurrentDirectoryInExePath".upper())
    assert {k.upper() for k in ambiente} <= ammesse, ambiente - ammesse
    testo = json.dumps(uscita["env"])
    for valore in [*CHIAVI_ALTRUI.values(), SEGRETO]:
        assert valore not in testo


def test_cli_esterna_con_prompt_negli_argomenti_rifiutata(cli_finta):
    with pytest.raises(providers.ProviderError, match="stdin"):
        _corri("codex exec {prompt}", cli_finta)
    assert not (cli_finta / "partita.txt").exists()


def test_comando_generico_tiene_il_suo_ambiente(cli_finta):
    # un comando del capo che non e' una CLI esterna resta com'era (ambiente dell'host)
    probe = "import os; print(os.environ.get('GITHUB_TOKEN', 'assente'))"
    assert (
        _corri(f'"{sys.executable}" -c "{probe}"', cli_finta).strip()
        == CHIAVI_ALTRUI["GITHUB_TOKEN"]
    )


def test_freno_tirato_nessun_processo_parte(cli_finta):
    visti: list = []

    def freno(agent):
        visti.append(agent.get("id"))
        return "tutto fermo: il freno e' tirato dal pannello"

    enclosure.install(brake=freno)
    with pytest.raises(providers.ProviderError, match="freno"):
        _corri("codex exec", cli_finta)
    assert visti == ["c1"] and not (cli_finta / "partita.txt").exists()
    # anche un comando generico si ferma prima di partire
    with pytest.raises(providers.ProviderError, match="freno"):
        _corri(f"\"{sys.executable}\" -c \"open('partita.txt', 'w')\"", cli_finta)
    assert not (cli_finta / "partita.txt").exists()


def test_freno_lasciato_il_processo_parte(cli_finta):
    enclosure.install(brake=lambda agent: "")
    _corri("codex exec", cli_finta)
    # S16b: la CLI lavora nella copia del progetto, il progetto non cambia
    assert not (cli_finta / "partita.txt").exists()
    assert list((cli_finta.parent / "recinto").rglob("partita.txt"))


def test_chiave_negli_argomenti_rifiutata_prima_del_recinto(cli_finta, monkeypatch):
    # il recinto chiede l'ok mostrando il comando (registro, evento, webhook): la chiave
    # non deve arrivarci
    visti: list = []

    def prepare(*args, **kwargs):
        visti.append(args)
        raise AssertionError("prepare non doveva partire")

    monkeypatch.setattr(enclosure, "prepare", prepare)
    with pytest.raises(providers.ProviderError, match="segreto"):
        _corri(f"codex exec --key {SEGRETO}", cli_finta)
    with pytest.raises(providers.ProviderError, match="chiave"):
        _corri("codex exec --token ghp_ALTRO0000000000000000000000000000000", cli_finta)
    assert visti == []


@pytest.mark.parametrize(
    "comando",
    [
        "npx @openai/codex exec",
        "npm exec codex",
        "cmd /c codex",
        'bash -lc "codex exec"',
        # LOW di S16a: il percorso tra virgolette dopo `cmd /c` partiva con tutte le chiavi
        ["cmd", "/c", r'"C:\Program Files\nodejs\codex.cmd" exec'],
    ],
)
def test_cli_dietro_un_lanciatore_rifiutata(cli_finta, comando):
    with pytest.raises(providers.ProviderError, match="lanciatore"):
        _corri(comando, cli_finta)
    assert not (cli_finta / "partita.txt").exists()


def test_cli_piantata_nella_cartella_di_lavoro_rifiutata(cli_finta):
    finta = cli_finta / ("codex.bat" if os.name == "nt" else "codex")
    finta.write_text("finto", encoding="utf-8")
    with pytest.raises(providers.ProviderError, match="worktree"):
        _corri(f'"{finta}" exec', cli_finta)
    assert not (cli_finta / "partita.txt").exists()


def test_cli_che_fallisce_spiega_le_chiavi_mancanti(cli_finta):
    with pytest.raises(providers.ProviderError) as preso:
        _corri("codex exec", cli_finta, testo="ESCI subito")
    testo = str(preso.value)
    assert "errore finto della cli" in testo and "chiavi" in testo
    assert "Error" not in testo


def test_freno_del_thread_vince_sul_globale():
    # piu' plance nello stesso processo (la suite): il freno e' quello di chi sta lavorando
    enclosure.install(brake=lambda agent: "tutto fermo")
    try:
        with enclosure.braking(lambda agent: ""):
            assert enclosure.halted({"id": "x"}) == ""
            with enclosure.braking(lambda agent: "in pausa"):
                assert enclosure.halted({}) == "in pausa"
            assert enclosure.halted({}) == ""
            altro: list = []
            filo = threading.Thread(target=lambda: altro.append(enclosure.halted({})))
            filo.start()
            filo.join()
            assert altro == ["tutto fermo"]
        assert enclosure.halted({}) == "tutto fermo"
        with enclosure.braking(None):
            assert enclosure.halted({}) == "tutto fermo"
    finally:
        enclosure.install()


def test_il_lavoro_dell_hub_legge_il_suo_freno():
    from types import SimpleNamespace

    from ryzhuk_os.hub import Hub

    enclosure.install(brake=lambda agent: "freno di un'altra plancia")
    try:
        finto = SimpleNamespace(
            _held=lambda: [],
            _governor_check=lambda who, thread: "",
            gate=SimpleNamespace(brake=lambda agent: ""),
        )
        visto = Hub._metered_run(finto, {"id": "a"}, "t", lambda: enclosure.halted({"id": "a"}))
        assert visto == ""
    finally:
        enclosure.install()


# -- il freno del gate ---------------------------------------------------------


def test_gate_brake_pausa_e_pausa_agente(tmp_path):
    store = Store(tmp_path / "hub.sqlite3")
    gate = Gate(store, lambda *_: None)
    assert gate.brake({"id": "a1"}) == ""
    assert gate.brake({}) == ""
    gate.agent_paused = lambda agent_id: agent_id == "a1"
    assert "pausa" in gate.brake({"id": "a1"}) and gate.brake({"id": "a2"}) == ""
    store.set_setting("pausa", True)
    assert "freno" in gate.brake({"id": "a2"})
    assert gate.may_start({"id": "a2"})[0] is False


# -- redazione per registro, eventi e webhook (S16b, `approve`) ------------------


@pytest.mark.parametrize(
    "testo",
    [
        f"curl -H 'x-api-key: {SEGRETO}' https://api.example",
        "export OPENAI_API_KEY=sk-proj-abcdefghijklmnopqrstuvwxyz0123",
        "token=ghp_abcdefghijklmnopqrstuvwxyz0123456789",
        "Authorization: Bearer abcdefghijklmnopqrstuvwxyz",
        "xox" + "b-1234567890-abcdefghijklmnopqrstuvwxyz",
        "-----BEGIN RSA PRIVATE KEY----- abcdefghijklmnopqrstuvwxyz",
    ],
)
def test_redazione_toglie_le_chiavi(testo):
    fuori = external_agent_env.redact(testo, (SEGRETO,))
    for pezzo in (SEGRETO, "sk-proj-abc", "ghp_abc", "abcdefghijklmnopqrstuvwxyz"):
        assert pezzo not in fuori
    assert "RIMOSS" in fuori


@pytest.mark.parametrize(
    "testo",
    [
        "sha256: " + "a" * 64,
        "git checkout 3657db4e0c13caf7de680c3d904b121759abe55e",
        "2026-12-11T10:20:30Z",
        r"C:\Users\capo\progetto\src\desk-organizer\main.py",
        "/home/capo/progetto/tokens.txt",
        "tokensIn: 1234, password_policy.md",
        "",
    ],
)
def test_redazione_lascia_i_dati_legittimi(testo):
    assert external_agent_env.redact(testo, (SEGRETO, "", None)) == testo  # type: ignore[arg-type]
