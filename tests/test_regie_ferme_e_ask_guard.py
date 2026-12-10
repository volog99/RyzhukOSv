"""Hook ask_guard e avviso delle regie ferme: solo dati e tempi finti, nessuna chiamata a claude."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude" / "hooks" / "ask_guard.py"


def _carica(percorso: Path, nome: str):
    spec = importlib.util.spec_from_file_location(nome, percorso)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rf = _carica(ROOT / "scripts" / "regie_ferme.py", "regie_ferme")


def _hook(payload: str):
    return subprocess.run(
        [sys.executable, "-I", str(HOOK)], input=payload, capture_output=True, text=True
    )


def test_ask_guard_blocca_askuserquestion():
    r = _hook(json.dumps({"tool_name": "AskUserQuestion", "tool_input": {}}))
    assert r.returncode == 2
    assert "ask_guard: niente AskUserQuestion" in r.stderr
    assert "docs/ottimizzazione/regia.md" in r.stderr


def test_ask_guard_lascia_passare_gli_altri_strumenti_e_i_guasti():
    assert _hook(json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}})).returncode == 0
    assert _hook("non è json").returncode == 0
    assert _hook("").returncode == 0
    assert _hook("[]").returncode == 0


def test_ask_guard_registrato_nelle_impostazioni():
    s = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    voci = {b["matcher"]: b for b in s["hooks"]["PreToolUse"]}
    assert "ask_guard.py" in voci["AskUserQuestion"]["hooks"][0]["command"]
    assert "Bash|PowerShell" in voci


def _sessione(tmp_path, sid, minuti_fa, ora):
    cartella = tmp_path / "C--proj"
    cartella.mkdir(exist_ok=True)
    f = cartella / f"{sid}.jsonl"
    f.write_text("{}", encoding="utf-8")
    t = ora - minuti_fa * 60
    os.utime(f, (t, t))


def test_regie_ferme_segnala_solo_oltre_soglia(tmp_path):
    ora = 1_000_000.0
    repo = "C:\\Users\\x\\Ryzhuk OS"
    agenti = [
        {
            "id": "a1",
            "cwd": repo + "\\.claude\\worktrees\\t",
            "sessionId": "s-a1",
            "name": "Regia T1",
            "state": "working",
        },
        {"id": "a2", "cwd": repo, "sessionId": "s-a2", "name": "Fresca", "state": "idle"},
        {"id": "a3", "cwd": repo, "sessionId": "s-a3", "name": "Finita", "state": "done"},
        {
            "id": "a4",
            "cwd": "C:\\Users\\x\\Altro",
            "sessionId": "s-a4",
            "name": "Altrove",
            "state": "working",
        },
        {"id": "a5", "cwd": repo, "sessionId": "s-a5", "name": "Senza file", "state": "working"},
    ]
    for sid, m in (("s-a1", 90), ("s-a2", 10), ("s-a3", 500), ("s-a4", 500)):
        _sessione(tmp_path, sid, m, ora)
    righe = rf.regie_ferme(agenti, repo.lower().replace("\\", "/"), tmp_path, ora, 60)
    assert righe == ["REGIA FERMA: Regia T1 (a1) stato working, ferma da 90 min"]
    assert rf.regie_ferme(agenti, repo, tmp_path, ora, 5)[-1].startswith("REGIA FERMA: Fresca")


def test_regie_con_subagent_recente_non_e_ferma(tmp_path):
    ora = 1_000_000.0
    repo = "/r"
    agenti = [{"id": "a1", "cwd": repo, "sessionId": "s-a1", "name": "Regia", "state": "working"}]
    _sessione(tmp_path, "s-a1", 120, ora)
    sub = tmp_path / "C--proj" / "s-a1" / "subagents"
    sub.mkdir(parents=True)
    f = sub / "agent-x.jsonl"
    f.write_text("{}", encoding="utf-8")
    os.utime(f, (ora - 300, ora - 300))
    assert rf.regie_ferme(agenti, repo, tmp_path, ora, 60) == []


def test_regie_ferme_valori_vuoti(tmp_path):
    assert rf.regie_ferme([], "/r", tmp_path, 1.0) == []
    assert rf.regie_ferme(None, "/r", tmp_path, 1.0) == []
    assert rf.regie_ferme([{"cwd": None}, "x", {}], "/r", tmp_path, 1.0) == []


def test_main_esce_1_con_regie_ferme_e_0_senza(tmp_path, monkeypatch, capsys):
    ora = 2_000_000.0
    agenti = [{"id": "z", "cwd": "/r", "sessionId": "s-z", "name": "Z", "state": "working"}]
    monkeypatch.setattr(rf, "_leggi_agenti", lambda: agenti)
    monkeypatch.setattr(rf.time, "time", lambda: ora)
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    proj = home / ".claude" / "projects" / "C--proj"
    proj.mkdir(parents=True)
    f = proj / "s-z.jsonl"
    f.write_text("{}", encoding="utf-8")
    os.utime(f, (ora - 7200, ora - 7200))
    monkeypatch.setattr(rf.Path, "home", classmethod(lambda cls: home))
    assert rf.main(["--repo", "/r"]) == 1
    assert "REGIA FERMA: Z (z) stato working, ferma da 120 min" in capsys.readouterr().out
    monkeypatch.setattr(rf, "_leggi_agenti", lambda: [])
    assert rf.main(["--repo", "/r"]) == 0


def test_main_senza_claude_non_fallisce(monkeypatch, capsys):
    def guasto():
        raise OSError("manca")

    monkeypatch.setattr(rf, "_leggi_agenti", guasto)
    assert rf.main([]) == 0
    assert "controllo saltato" in capsys.readouterr().out
