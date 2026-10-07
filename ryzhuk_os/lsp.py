"""Un client LSP in miniatura: un `jedi-language-server` in subprocess che
fornisce diagnostica, hover e definizioni sul codice Python dentro l'editor.

E' opzionale: se il server non e' installato (`pip install
jedi-language-server`) le rotte rispondono `available: false` e l'editor resta
un normale editor di testo. Il protocollo e' il solito JSON-RPC su stdio con
l'intestazione `Content-Length`, senza dipendenze.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

_HEADER = re.compile(rb"Content-Length:\s*(\d+)")


def _read_message(stream) -> dict | None:
    """Un messaggio completo dallo stdout del server, o None se si e' chiuso."""
    length = 0
    while True:
        line = stream.readline()
        if not line:
            return None
        if line in (b"\r\n", b"\n"):
            break
        match = _HEADER.match(line)
        if match:
            length = int(match.group(1))
    body = stream.read(length) if length else b""
    if not body:
        return None
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except json.JSONDecodeError:
        return {}


def installed() -> bool:
    """C'e' un jedi-language-server da avviare? (non avvia niente)"""
    return (
        shutil.which("jedi-language-server") is not None
        or importlib.util.find_spec("jedi_language_server") is not None
    )


def _file_path(uri: str) -> Path:
    parsed = urlparse(uri)
    path = unquote(parsed.path)
    if os.name == "nt" and path.startswith("/"):
        path = path[1:]
    return Path(path)


def _plain(node) -> str:
    """Un nodo di hover ridotto a testo."""
    if isinstance(node, str):
        return node
    if isinstance(node, dict):
        return node.get("value") or node.get("language") or ""
    return str(node)


class LspClient:
    """Un solo processo di lingua per tutto il server."""

    def __init__(self) -> None:
        self.process: subprocess.Popen[bytes] | None = None
        self.available = False
        self.error = ""
        self._root: Path | None = None
        self._lock = threading.Lock()
        self._next_id = 0
        self._pending: dict[int, threading.Event] = {}
        self._results: dict[int, dict] = {}
        self._diagnostics: dict[str, list[dict]] = {}
        self._thread: threading.Thread | None = None

    # -- ciclo di vita ----------------------------------------------------

    def start(self, root: Path) -> bool:
        if self.available and self._root == root:
            return True
        self.close()
        self._root = root
        exe = self._exe()
        if not exe:
            self.error = "jedi-language-server non installato"
            return False
        try:
            self.process = subprocess.Popen(
                exe,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except OSError as error:
            self.error = str(error)
            return False
        self.available = True
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()
        self._request(
            "initialize",
            {
                "processId": os.getpid(),
                "rootUri": root.resolve().as_uri(),
                "capabilities": {},
            },
            timeout=20,
        )
        self._notify("initialized", {})
        return True

    def _exe(self) -> list[str] | None:
        found = shutil.which("jedi-language-server")
        if found:
            return [found]
        return [sys.executable, "-m", "jedi_language_server"]

    def close(self) -> None:
        process = self.process
        if process is not None:
            try:
                process.terminate()
                process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
        self.process = None
        self.available = False
        self._pending.clear()
        self._results.clear()
        self._diagnostics.clear()

    # -- protocollo -------------------------------------------------------

    def _send(self, payload: dict) -> None:
        if not self.process or not self.process.stdin:
            return
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.process.stdin.write(
                b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body
            )
            self.process.stdin.flush()
        except OSError:
            pass

    def _request(self, method: str, params: dict, timeout: float = 8.0) -> dict | None:
        with self._lock:
            self._next_id += 1
            request_id = self._next_id
            event = threading.Event()
            self._pending[request_id] = event
            self._results[request_id] = {}
            self._send(
                {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
            )
        if not event.wait(timeout):
            return None
        with self._lock:
            self._pending.pop(request_id, None)
            return self._results.pop(request_id, None)

    def _notify(self, method: str, params: dict) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def _read_loop(self) -> None:
        stream = self.process.stdout if self.process else None
        if not stream:
            return
        while True:
            message = _read_message(stream)
            if message is None:
                break
            if message.get("id") is not None:
                with self._lock:
                    event = self._pending.get(message["id"])
                    if event:
                        self._results[message["id"]] = message
                        event.set()
            elif message.get("method") == "textDocument/publishDiagnostics":
                params = message.get("params") or {}
                uri = params.get("uri") or ""
                self._diagnostics[uri] = params.get("diagnostics") or []

    # -- documenti --------------------------------------------------------

    def _uri(self, root: Path, path: str) -> str:
        return (root / path).resolve().as_uri()

    def open(self, root: Path, path: str, text: str) -> list[dict]:
        if not self.start(root):
            return []
        uri = self._uri(root, path)
        self._diagnostics.pop(uri, None)
        self._notify(
            "textDocument/didOpen",
            {
                "textDocument": {
                    "uri": uri,
                    "languageId": "python",
                    "version": 1,
                    "text": text,
                }
            },
        )
        return self._clean(self._wait(uri))

    def change(self, root: Path, path: str, text: str) -> list[dict]:
        if not self.start(root):
            return []
        uri = self._uri(root, path)
        self._notify(
            "textDocument/didChange",
            {
                "textDocument": {"uri": uri, "version": 1},
                "contentChanges": [{"text": text}],
            },
        )
        return self._clean(self._wait(uri))

    def hover(self, root: Path, path: str, line: int, column: int) -> dict | None:
        if not self.start(root):
            return None
        response = self._request(
            "textDocument/hover",
            {
                "textDocument": {"uri": self._uri(root, path)},
                "position": {"line": line, "character": column},
            },
        )
        if not response:
            return None
        result = response.get("result")
        if not result:
            return None
        contents = result.get("contents") or {}
        if isinstance(contents, list):
            text = "\n".join(_plain(c) for c in contents)
        else:
            text = _plain(contents)
        return {"text": text}

    def definition(self, root: Path, path: str, line: int, column: int) -> dict | None:
        if not self.start(root):
            return None
        response = self._request(
            "textDocument/definition",
            {
                "textDocument": {"uri": self._uri(root, path)},
                "position": {"line": line, "character": column},
            },
        )
        if not response:
            return None
        result = response.get("result")
        if not result:
            return None
        items = result if isinstance(result, list) else [result]
        for item in items:
            uri = item.get("targetUri") or item.get("uri") or ""
            if not uri:
                continue
            start = (item.get("range") or {}).get("start") or {}
            return {
                "path": self._relative(root, uri),
                "line": start.get("line", 0),
                "column": start.get("character", 0),
            }
        return None

    def diagnostics(self, root: Path, path: str) -> list[dict]:
        return self._clean(self._diagnostics.get(self._uri(root, path), []))

    # -- aiuti ------------------------------------------------------------

    def _wait(self, uri: str, wait: float = 1.5) -> list[dict]:
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            if uri in self._diagnostics:
                return self._diagnostics[uri]
            time.sleep(0.05)
        return self._diagnostics.get(uri, [])

    @staticmethod
    def _clean(raw: list[dict]) -> list[dict]:
        out: list[dict] = []
        for item in raw:
            rng = item.get("range") or {}
            start = rng.get("start") or {}
            end = rng.get("end") or {}
            out.append(
                {
                    "line": start.get("line", 0),
                    "column": start.get("character", 0),
                    "endLine": end.get("line", 0),
                    "endColumn": end.get("character", 0),
                    "severity": item.get("severity", 3),
                    "message": item.get("message", ""),
                    "code": item.get("code"),
                }
            )
        return out

    def _relative(self, root: Path, uri: str) -> str:
        try:
            return str(_file_path(uri).relative_to(root.resolve())).replace("\\", "/")
        except (ValueError, OSError):
            return uri
