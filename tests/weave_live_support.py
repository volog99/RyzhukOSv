"""Pezzi comuni dei test del Live Workspace: archivio finto, agenti, controlli, flusso."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.gate import Gate
from ryzhuk_os.store import Store
from ryzhuk_os.weave_live import CAPABILITY, LiveWorkspace
from ryzhuk_os.weave_live_verify import GateCommand

PY = sys.executable
SRC = "def f():\n    return 1\n\n\ndef g():\n    return 2\n"
GATES = {
    "ok": GateCommand("ok", (PY, "-c", "print('ok')")),
    "fail": GateCommand("fail", (PY, "-c", "import sys; sys.exit(3)")),
}


def agent(name: str, allowed: bool = True, extra: tuple = ()) -> dict:
    params = {"permessi": {CAPABILITY: "on", **{key: "on" for key in extra}}} if allowed else {}
    return {"id": name, "name": name, "params": params}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class LiveCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.store = Store(self.base / "db" / "hub.sqlite3")
        self.gate = Gate(self.store, lambda _event: None)
        self.clock = Clock()
        self.a, self.b, self.boss = agent("a"), agent("b"), agent("capo")
        self.checker = agent("verificatore", extra=("comandi",))  # avvia i controlli, non propone
        self.sources = self.base / "sorgenti"
        self.sources.mkdir()
        self.ws = self.open()
        self.addCleanup(self.close)

    def close(self):
        self.ws.close()
        self.store.close()
        self.tmp.cleanup()

    def open(self, **extra):
        options = dict(
            gates=GATES,
            clock=self.clock,
            approval_check=lambda p, by: by == "capo",
            projects_root=self.sources,
        )
        options.update(extra)
        return LiveWorkspace(self.base / "state", gate=self.gate, **options)

    def project(self, files=None, name="p"):
        if files is None:
            files = {"m.py": SRC.encode(), "README.md": b"# t\n"}
        return self.ws.create_project(self.boss, name, files)

    def propose(self, who, head, writes, key, project="p", **kw):
        return self.ws.propose(
            who,
            project,
            task_id="T",
            base_revision=head,
            intent="prova",
            writes=writes,
            idempotency_key=key,
            **kw,
        )

    def land(self, who, tid):
        """Riconcilia, verifica, approva, promuove: ritorna il risultato della promozione."""
        self.assertEqual(self.ws.reconcile(who, tid)["status"], "CANDIDATE")
        self.assertEqual(self.ws.verify(self.checker, tid)["state"], "VERIFIED")
        self.ws.approve(self.boss, tid, "capo")
        return self.ws.promote(who, tid)
