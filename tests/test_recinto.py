"""PG0a «Recinto»: un agente non legge le chiavi della plancia.

Dati finti in `tmp_path`, nessuna rete, nessun Docker vero: il contenitore si
finge (si controlla il comando che partirebbe), il terminale si finge con un
processo che esegue davvero il comando nella cartella data.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from ryzhuk_os import permissions, providers
from ryzhuk_os import terminal as terminal_mod
from ryzhuk_os.hub import Hub
from ryzhuk_os.store import Store

FAKE_KEY = "CHIAVE-FINTA-0123456789abcdef"


@pytest.fixture
def plancia(tmp_path):
    """Una radice di plancia finta, con `data/fernet.key` finto."""
    root = tmp_path / "plancia"
    (root / "data").mkdir(parents=True)
    (root / "data" / "fernet.key").write_text(FAKE_KEY, encoding="utf-8")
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
    """Finto PTY: esegue davvero ogni comando nella sua cartella."""

    made: list = []

    def __init__(self, command=None, cwd=None, cols=80, rows=24):
        self.argv = terminal_mod.split_command(command) if command else None
        self.cwd = cwd
        ShellTerminal.made.append(self)

    def alive(self):
        return True

    def run(self, command, timeout=20.0, settle=0.3):
        done = subprocess.run(
            command, shell=True, cwd=self.cwd, capture_output=True, text=True, timeout=30
        )
        return {"output": done.stdout + done.stderr, "code": done.returncode, "closed": False}


@pytest.fixture
def hub(tmp_path, monkeypatch):
    store = Store(tmp_path / "archivio" / "hub.sqlite3")
    events: list = []
    ShellTerminal.made = []
    monkeypatch.setattr(terminal_mod, "Terminal", ShellTerminal)
    return Hub(store, events.append)


def test_oggi_un_agente_terminal_della_missione_legge_la_chiave(tmp_path, plancia):
    agent = {
        "id": "a1",
        "kind": "terminal",
        "params": {
            "command": _reader(tmp_path, plancia / "data" / "fernet.key"),
            "createdBy": "missione:m1",
        },
    }
    chunks: list = []
    providers.run(agent, "", "", [{"role": "user", "content": "x"}], chunks.append)
    assert FAKE_KEY in "".join(chunks)


def test_oggi_il_terminale_degli_agenti_legge_la_chiave(hub, plancia):
    hub.store.set_setting("cap.terminale", permissions.ON)
    agent = hub.store.add_agent(name="Operaio")
    command = f'"{sys.executable}" -c "print(open(r\'{plancia / "data" / "fernet.key"}\').read())"'
    report = hub.run_terminal(agent, [command])
    assert FAKE_KEY in report
