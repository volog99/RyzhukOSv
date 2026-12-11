"""Hook bash_guard (comandi pesanti), read_guard e limiti dei subagent: solo dati finti, nessuna chiamata a claude."""

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / ".claude" / "hooks"


def _carica(nome: str):
    spec = importlib.util.spec_from_file_location(nome, HOOKS / f"{nome}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cp = _carica("comandi_pesanti")
la = _carica("limiti_agente")


def _hook(nome: str, payload) -> subprocess.CompletedProcess:
    testo = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run(
        [sys.executable, "-I", str(HOOKS / nome)],
        input=testo,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "comando",
    [
        "python -m mypy ryzhuk_os",
        "mypy ryzhuk_os",
        "timeout 600 python -m scripts.mypy_baseline",
        "cd ryzhuk_os && py -3 -m mypy .",
        "C:/Python311/python.exe -I -m mypy x",
        "/usr/bin/python3.11 scripts/mypy_baseline.py",
        "env A=1 dmypy run",
        "uv run mypy .",
        "bash -c 'python -m mypy x'",
        "echo $(python -m mypy x)",
    ],
)
def test_mypy_fermato(comando):
    assert cp.MYPY in cp.problemi(comando)


@pytest.mark.parametrize(
    "comando",
    [
        "python scripts/quality_gate.py",
        "py -3 -I -m scripts.quality_gate",
        "python -m pytest",
        "python -m pytest -q",
        "pytest tests",
        "python -m pytest . -x",
        "python -m pytest tests/test_*.py -q",
        "python -m pytest tests/a.py tests/b.py tests/c.py tests/d.py",
        "python -m unittest discover",
        "python -m unittest",
        "timeout 900 python -m pytest tests/ -q 2>&1 | tail -5",
        "tox",
    ],
)
def test_suite_fermata(comando):
    assert cp.SUITE in cp.problemi(comando)


@pytest.mark.parametrize(
    "comando",
    [
        "python -m pytest tests/test_x.py -q -k foo",
        "timeout 120 python -m pytest tests/test_x.py::test_a tests/test_y.py -q 2>&1 | tail -15",
        "python -m pytest tests/a.py tests/b.py tests/c.py -q -p no:cacheprovider",
        "python -m unittest tests.test_x",
        "ruff check scripts/x.py && ruff format --check scripts/x.py",
        "grep -n mypy scripts/mypy_baseline.py",
        "grep -rn 'python -m mypy' docs",
        'gh pr create --title "PV3" --body "niente python -m mypy in locale, pytest tests"',
        "git commit -m 'python -m mypy e pytest tests'",
        "cat <<'EOF' | gh pr create --body-file -\npython -m mypy\npytest tests\nEOF",
        "git log --oneline -3",
        "find . -name '*.py'",
        "find scripts -name x",
        "ls -la",
        "python -c 'print(1)'",
        "",
        "   ",
    ],
)
def test_permessi_e_falsi_positivi(comando):
    assert cp.problemi(comando, cwd=str(ROOT)) == []


@pytest.mark.parametrize(
    "comando, cwd",
    [
        ("find / -name x", ""),
        ("find /c -name x", ""),
        ("find C:\\ -name x", ""),
        ("find ~ -name '*.md'", ""),
        ("find $HOME -name x", ""),
        ("find /c/Users/qualcuno -name x", ""),
        ("find . -name x", "/"),
        ("cd ~ && find . -name x", "C:/progetto"),
        ("Get-ChildItem -Recurse C:\\ -Filter x", ""),
        ("ls -R /", ""),
    ],
)
def test_ricerche_sul_disco_fermate(comando, cwd):
    assert cp.DISCO in cp.problemi(comando, cwd)


def test_stampa_di_file_grandi(tmp_path):
    grande = tmp_path / "grande.log"
    grande.write_text("x" * 40_000, encoding="utf-8")
    (tmp_path / "piccolo.txt").write_text("y", encoding="utf-8")
    cwd = str(tmp_path)
    assert any("grande.log" in p for p in cp.problemi("cat grande.log", cwd))
    assert any("grande.log" in p for p in cp.problemi(f"cat {grande}", ""))
    assert cp.problemi("Get-Content grande.log", cwd)
    for permesso in (
        "cat grande.log | head -40",
        "cat piccolo.txt",
        "cat manca.txt",
        "Get-Content grande.log -TotalCount 40",
        "cat > grande.log <<'EOF'\nx\nEOF",
        "sed -n 1,40p grande.log",
    ):
        assert cp.problemi(permesso, cwd) == [], permesso


def test_redirezioni_e_parentesi_non_spezzano():
    assert cp.segmenti("git log 2>&1 | tail -3") == [
        (["git", "log", "2>&1"], "|"),
        (["tail", "-3"], ""),
    ]
    assert cp.segmenti("echo x >&2; cat <&3") == [(["echo", "x", ">&2"], ";"), (["cat", "<&3"], "")]
    assert cp.segmenti("ls &> f") == [(["ls", "&>", "f"], "")]
    assert cp.segmenti("git stash drop stash@{0}") == [(["git", "stash", "drop", "stash@{0}"], "")]
    for comando in (
        "git log 2>&1 | tail -5",
        "gh pr checks 84 | head -3",
        "git stash show stash@{1} 2>&1",
    ):
        assert cp.solo_chiusura(comando), comando
    assert not cp.solo_chiusura("git log | python -c 'x'")


def test_segmenti_e_operatori():
    segs = cp.segmenti("a 'b c' && d | e || f; g")
    assert segs == [(["a", "b c"], "&&"), (["d"], "|"), (["e"], "||"), (["f"], ";"), (["g"], "")]
    assert cp.segmenti("") == []


def test_bash_guard_blocca_mypy_anche_in_powershell_e_resta_permissivo_sui_guasti():
    r = _hook(
        "bash_guard.py", {"tool_name": "PowerShell", "tool_input": {"command": "py -3 -m mypy ."}}
    )
    assert r.returncode == 2 and "mypy in locale" in r.stderr and "CI" in r.stderr
    ok = _hook("bash_guard.py", {"tool_name": "Bash", "tool_input": {"command": "git status"}})
    assert ok.returncode == 0 and ok.stdout == ""
    assert _hook("bash_guard.py", "non è json").returncode == 0
    assert _hook("bash_guard.py", {"tool_input": {}}).returncode == 0


def _transcript(
    cartella: Path, turni: int, contesto: int, agente="abc", tipo="esecutore-tappa"
) -> dict:
    principale = cartella / "sessione.jsonl"
    principale.write_text("{}\n", encoding="utf-8")
    sub = cartella / "sessione" / "subagents"
    sub.mkdir(parents=True, exist_ok=True)
    righe = []
    for i in range(turni):
        uso = {"input_tokens": 10, "cache_read_input_tokens": contesto - 10}
        msg = {"id": f"m{i}", "usage": uso, "content": []}
        righe.append(json.dumps({"type": "assistant", "message": msg}))
        righe.append(json.dumps({"type": "assistant", "message": msg}))  # stesso turno, due blocchi
    righe.append("{rotto")
    (sub / f"agent-{agente}.jsonl").write_text("\n".join(righe) + "\n", encoding="utf-8")
    (sub / f"agent-{agente}.meta.json").write_text(
        json.dumps({"agentType": tipo}), encoding="utf-8"
    )
    return {"agent_id": agente, "transcript_path": str(principale)}


def test_blocco_solo_per_gli_esecutori(tmp_path):
    base = _transcript(tmp_path, 130, 50_000, tipo="revisore-pr")
    livello, testo = la.stato(base)
    assert livello == "avviso" and "rapporto" in testo  # sola lettura: avviso, mai blocco
    assert (
        la.stato({**base, "agent_type": "esecutore-tappa"})[0] == "chiusura"
    )  # il payload vale sul meta
    assert la.stato({**base, "agent_type": "ricercatore-riuso"})[0] == "avviso"
    r = _hook("bash_guard.py", {**base, "tool_name": "Bash", "tool_input": {"command": "ls"}})
    assert r.returncode == 0
    (tmp_path / "sessione" / "subagents" / "agent-abc.meta.json").unlink()
    assert la.stato(base)[0] == "avviso"  # tipo ignoto: niente blocco


def test_limiti_guasti_non_spengono_le_altre_regole(tmp_path):
    (tmp_path / "sessione" / "subagents" / "agent-abc.jsonl").mkdir(parents=True)  # stato() solleva
    (tmp_path / "sessione.jsonl").write_text("{}", encoding="utf-8")
    base = {"agent_id": "abc", "transcript_path": str(tmp_path / "sessione.jsonl")}
    r = _hook(
        "bash_guard.py",
        {**base, "tool_name": "Bash", "tool_input": {"command": "git push --no-verify"}},
    )
    assert r.returncode == 2 and "pre-push non si salta" in r.stderr


def test_limiti_solo_per_i_subagent(tmp_path):
    base = _transcript(tmp_path, 130, 50_000)
    assert la.misura(la.transcript(base)) == (130, 50_000)
    assert la.stato({"transcript_path": base["transcript_path"]}) == ("", "")  # sessione principale
    assert la.stato({}) == ("", "")
    assert la.stato({"agent_id": "manca", "transcript_path": base["transcript_path"]}) == ("", "")
    assert la.stato(base)[0] == "chiusura"


@pytest.mark.parametrize(
    "turni, contesto, atteso",
    [
        (10, 40_000, ""),
        (100, 40_000, "avviso"),
        (101, 40_000, ""),  # un avviso ogni 5 turni
        (20, 90_000, "avviso"),
        (119, 40_000, ""),
        (120, 40_000, "chiusura"),
        (30, 100_000, "chiusura"),
    ],
)
def test_soglie(tmp_path, turni, contesto, atteso):
    assert la.stato(_transcript(tmp_path, turni, contesto))[0] == atteso


def test_hook_in_chiusura_lascia_solo_git_gh_e_commit(tmp_path):
    base = _transcript(tmp_path, 120, 60_000)
    for comando in (
        "git push -u origin x",
        "gh pr create --body-file - <<'EOF'\nnota\nEOF",
        "bash scripts/commit.sh 'm'",
    ):
        r = _hook(
            "bash_guard.py", {**base, "tool_name": "Bash", "tool_input": {"command": comando}}
        )
        assert r.returncode == 0, comando
    r = _hook("bash_guard.py", {**base, "tool_name": "Bash", "tool_input": {"command": "ls"}})
    assert r.returncode == 2 and "chiudi ora" in r.stderr
    r = _hook("read_guard.py", {**base, "tool_name": "Read", "tool_input": {"file_path": __file__}})
    assert r.returncode == 2 and "nota di passaggio" in r.stderr


def test_hook_avviso_come_contesto_aggiuntivo(tmp_path):
    base = _transcript(tmp_path, 105, 60_000)
    r = _hook("bash_guard.py", {**base, "tool_name": "Bash", "tool_input": {"command": "ls"}})
    uscita = json.loads(r.stdout)["hookSpecificOutput"]
    assert r.returncode == 0 and uscita["hookEventName"] == "PreToolUse"
    assert "105 turni" in uscita["additionalContext"]


def test_read_guard_file_grandi(tmp_path):
    grande = tmp_path / "grande.py"
    grande.write_text("x = 1\n" * 6000, encoding="utf-8")
    immagine = tmp_path / "foto.png"
    immagine.write_bytes(b"\0" * 40_000)
    for nome in ("doc.pdf", "quaderno.ipynb"):
        (tmp_path / nome).write_bytes(b"\0" * 40_000)
    r = _hook("read_guard.py", {"tool_name": "Read", "tool_input": {"file_path": str(grande)}})
    assert r.returncode == 2 and "offset e limit" in r.stderr and "grande.py" in r.stderr
    for ingresso in (
        {"file_path": str(grande), "limit": 100},
        {"file_path": str(grande), "offset": 10, "limit": 50},
        {"file_path": str(immagine)},
        {"file_path": __file__},
        {"file_path": str(tmp_path / "manca.py")},
        {"file_path": str(grande), "allow_large": True},
        {"file_path": str(tmp_path / "doc.pdf")},
        {"file_path": str(tmp_path / "quaderno.ipynb")},
        {"file_path": ""},
        {},
    ):
        assert _hook("read_guard.py", {"tool_name": "Read", "tool_input": ingresso}).returncode == 0
    assert _hook("read_guard.py", "").returncode == 0


def _frontmatter(testo: str) -> dict:
    blocco = re.match(r"^---\n(.*?)\n---\n", testo, re.S)
    assert blocco, "frontmatter mancante"
    return dict(re.findall(r"^(\w+):\s*(.*)$", blocco.group(1), re.M))


def test_ogni_agente_ha_un_tetto_di_turni_con_margine():
    agenti = sorted((ROOT / ".claude" / "agents").glob("*.md"))
    assert agenti
    for f in agenti:
        fm = _frontmatter(f.read_text(encoding="utf-8").replace("\r\n", "\n"))
        assert fm.get("maxTurns", "").isdigit(), f"{f.name}: manca maxTurns"
        assert int(fm["maxTurns"]) <= la.CHIUSURA_TURNI + 20, f"{f.name}: maxTurns oltre il margine"


def test_hook_registrati_nelle_impostazioni_senza_permessi_nuovi():
    s = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    voci = {b["matcher"]: b["hooks"][0]["command"] for b in s["hooks"]["PreToolUse"]}
    assert "read_guard.py" in voci["Read"] and "bash_guard.py" in voci["Bash|PowerShell"]
    assert "permissions" not in s


def test_nessun_file_di_hook_dimenticato():
    nomi = {p.name for p in HOOKS.glob("*.py")}
    assert {"bash_guard.py", "read_guard.py", "comandi_pesanti.py", "limiti_agente.py"} <= nomi
    assert os.path.getsize(HOOKS / "comandi_pesanti.py") < 30_000
