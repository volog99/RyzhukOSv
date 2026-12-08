"""Reproduce the handoff check with the real Linux server and an empty archive."""

import json
import re
import shutil
import subprocess
import sys
import time
import uuid
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
HANDOFFS = "/api/operating/handoffs"
READY = re.compile(rb"Ryzhuk OS su http://localhost:(\d+)")
# The child only listens. It must not reach models, connectors or other services,
# even if the machine running the check already has them.
ISOLATE_CHILD = """\
import sys
def guard(event, args):
    if event == 'socket.connect' or (
        event == 'socket.getaddrinfo' and args[0] not in ('127.0.0.1', 'localhost', None)
    ):
        raise OSError('outgoing network disabled in handoff check')
sys.addaudithook(guard)
"""


@contextmanager
def _server(root: Path, run: int):
    env = {"HOME": str(root / "home"), "PYTHONPATH": str(root), "PATH": "",
           "PYTHONDONTWRITEBYTECODE": "1", "RYZHUK_OS_PORT": "0"}
    log = root / f"server-{run}.log"
    with log.open("wb") as stream:
        child = subprocess.Popen(
            [sys.executable, "-u", "-m", "ryzhuk_os.server"],
            cwd=root, env=env, stdout=stream, stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 10
            match = None
            while time.monotonic() < deadline and child.poll() is None:
                match = READY.search(log.read_bytes())
                if match is not None:
                    break
                time.sleep(.025)
            if match is None:
                raise RuntimeError(f"server di prova {run} non avviato (uscita: {child.poll()})")
            port = int(match.group(1))
            token = (root / "data" / "token.txt").read_text(encoding="utf-8").strip()

            def request(method, path, expected, body=None, *, authorized=True):
                headers = {"Content-Type": "application/json"}
                if authorized:
                    headers["X-Hub-Token"] = token
                with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as connection:
                    connection.request(method, path, None if body is None else json.dumps(body), headers)
                    response = connection.getresponse()
                    raw = response.read()
                    if response.status != expected:
                        raise AssertionError(f"{method} {path}: HTTP {response.status}, atteso {expected}")
                    return raw if path == "/" else json.loads(raw)

            yield request
        finally:
            if child.poll() is None:
                child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)


def _check(root: Path) -> None:
    with _server(root, 1) as request:
        assert b"Consegne tra agenti" in request("GET", "/", 200)
        request("GET", HANDOFFS, 403, authorized=False)
        writer = request("POST", "/api/agents", 200, {"name": "Scrittore di prova"})["agent"]["id"]
        reviewer = request("POST", "/api/agents", 200, {"name": "Revisore di prova"})["agent"]["id"]
        order = request("POST", HANDOFFS + "/order", 201, {
            "titolo": "Guida di prova", "obiettivo": "Scrivere una guida",
            "agente": writer, "submissionId": uuid.uuid4().hex,
        })["order"]
        payload = {
            "incarico": order["id"], "destinatario": reviewer,
            "riepilogo": "Bozza pronta", "riferimento": "guida.md",
            "prossimo passo": "Rivedere la bozza", "expectedRevision": order["revision"],
            "submissionId": uuid.uuid4().hex,
        }
        proposal = request("POST", HANDOFFS, 201, payload)["proposalId"]
        rejected = request("POST", f"{HANDOFFS}/{proposal}/decide", 200, {
            "azione": "rifiuta", "motivo": "Serve un esempio",
        })
        assert rejected["status"] == "rejected"
        payload["submissionId"] = uuid.uuid4().hex
        second = request("POST", HANDOFFS, 201, payload)["proposalId"]
        decide = f"{HANDOFFS}/{second}/decide"

    with _server(root, 2) as request:
        view = request("GET", HANDOFFS, 200)
        assert any(p["message_id"] == second and p["status"] == "pending" for p in view["proposals"])
        assert any(o["id"] == order["id"] and o["assignedAgent"] == writer for o in view["orders"])
        first = request("POST", decide, 200, {"azione": "accetta"})["order"]
        assert (first["assignedAgent"], first["state"]) == (reviewer, "assigned")

    with _server(root, 3) as request:
        repeated = request("POST", decide, 200, {"azione": "accetta"})["order"]
        assert repeated == first
        view = request("GET", HANDOFFS, 200)
        assert len(view["orders"]) == 1
        assert {p["message_id"]: p["status"] for p in view["proposals"]} == {
            proposal: "rejected", second: "accepted",
        }


def main() -> None:
    if not sys.platform.startswith("linux") or not __debug__:
        raise SystemExit("Eseguire questa prova su Linux, senza python -O.")
    with TemporaryDirectory(prefix="ryzhuk-handoff-check-") as directory:
        root = Path(directory)
        for folder in ("ryzhuk_os", "schemas"):
            shutil.copytree(ROOT / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
        (root / "home").mkdir()
        (root / "sitecustomize.py").write_text(ISOLATE_CHILD, encoding="utf-8")
        _check(root)
    print("Consegne verificate con due riavvii del server Linux e nessun modello avviato.")


if __name__ == "__main__":
    main()
