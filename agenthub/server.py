"""The HTTP face of the hub: a REST API, a live stream, and the page itself.

Everything the page does goes through the same API a script can call, because
"add an agent from the terminal" and "add an agent from the page" have to be the
same operation - otherwise one of the two drifts.

The API needs a token. It lives in data/token.txt, is created on first run and
printed at startup, so the CLI and any curl you write can read it. The server
binds the loopback address only: this is a console for the machine it runs on.
"""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import providers
from .hub import Hub
from .store import Store, secret_protection

ROOT = Path(__file__).resolve().parents[1]
TOKEN_FILE = ROOT / "data" / "token.txt"
PAGE_FILE = Path(__file__).resolve().parent / "web" / "index.html"
PORT = int(os.environ.get("AGENTHUB_PORT", "8801"))


def load_token() -> str:
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    if TOKEN_FILE.exists():
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = uuid.uuid4().hex
    TOKEN_FILE.write_text(token, encoding="utf-8")
    return token


TOKEN = load_token()
STORE = Store()
SUBSCRIBERS: list[queue.Queue] = []
SUBSCRIBERS_LOCK = threading.Lock()


def publish(message: dict) -> None:
    payload = json.dumps(message, ensure_ascii=False)
    with SUBSCRIBERS_LOCK:
        channels = list(SUBSCRIBERS)
    for channel in channels:
        try:
            channel.put_nowait(payload)
        except queue.Full:
            pass          # un osservatore lento perde questo delta, non blocca gli altri


HUB = Hub(STORE, publish)


def agent_view(agent: dict) -> dict:
    """An agent as the page sees it: with whether it can actually be used."""
    secret = (STORE.credential_secret(agent["credentialId"])
              if agent.get("credentialId") else "")
    ready, why = providers.probe(agent, secret)
    return {**agent, "ready": ready, "why": why}


def snapshot() -> dict:
    return {
        "kind": "snapshot",
        "agents": [agent_view(a) for a in STORE.agents()],
        "rooms": STORE.rooms(),
        "credentials": STORE.credentials(),
        "totals": STORE.totals(),
        "jobs": HUB.running_jobs(),
        "protection": secret_protection(),
        "serverTime": time.time(),
    }


def _announce_agents() -> None:
    publish({"kind": "agents", "agents": [agent_view(a) for a in STORE.agents()]})


def _announce_rooms() -> None:
    publish({"kind": "rooms", "rooms": STORE.rooms()})


# ------------------------------------------------------------- routing

ROUTES: list[tuple[str, str, object]] = []


def route(method: str, pattern: str):
    def wrap(function):
        ROUTES.append((method, re.compile("^" + pattern + "$"), function))
        return function
    return wrap


@route("GET", "/api/state")
def _state(_match, _body, _query):
    return snapshot()


@route("GET", "/api/messages")
def _messages(_match, _body, query):
    thread = (query.get("thread") or [""])[0]
    return {"thread": thread, "messages": STORE.messages(thread)}


@route("POST", "/api/credentials")
def _add_credential(_match, body, _query):
    if not body.get("secret"):
        return {"error": "manca la chiave"}, 400
    credential = STORE.add_credential(
        body.get("provider") or "custom", body.get("label") or "",
        body["secret"], body.get("baseUrl") or "")
    publish({"kind": "credentials", "credentials": STORE.credentials()})
    return {"credential": credential}


@route("DELETE", "/api/credentials/([a-f0-9]+)")
def _delete_credential(match, _body, _query):
    STORE.delete_credential(match.group(1))
    publish({"kind": "credentials", "credentials": STORE.credentials()})
    _announce_agents()
    return {"deleted": match.group(1)}


@route("GET", "/api/agents")
def _list_agents(_match, _body, _query):
    return {"agents": [agent_view(a) for a in STORE.agents()]}


@route("POST", "/api/agents")
def _add_agent(_match, body, _query):
    if not body.get("name"):
        return {"error": "manca il nome dell'agente"}, 400
    agent = STORE.add_agent(**body)
    _announce_agents()
    return {"agent": agent_view(agent)}


@route("PATCH", "/api/agents/([a-f0-9]+)")
def _update_agent(match, body, _query):
    agent = STORE.update_agent(match.group(1), **body)
    if not agent:
        return {"error": "agente sconosciuto"}, 404
    _announce_agents()
    return {"agent": agent_view(agent)}


@route("DELETE", "/api/agents/([a-f0-9]+)")
def _delete_agent(match, _body, _query):
    STORE.delete_agent(match.group(1))
    _announce_agents()
    _announce_rooms()
    return {"deleted": match.group(1)}


@route("POST", "/api/agents/([a-f0-9]+)/say")
def _say(match, body, _query):
    text = (body.get("text") or "").strip()
    if not text:
        return {"error": "messaggio vuoto"}, 400
    result = HUB.say_to_agent(match.group(1), text)
    return (result, 400) if result.get("error") else result


@route("POST", "/api/rooms")
def _add_room(_match, body, _query):
    room = STORE.add_room(body.get("name") or "stanza", body.get("topic") or "",
                          body.get("mode") or "manual")
    if body.get("members"):
        STORE.set_room_members(room["id"], body["members"])
        room = STORE.room(room["id"])
    _announce_rooms()
    return {"room": room}


@route("PATCH", "/api/rooms/([a-f0-9]+)")
def _update_room(match, body, _query):
    room = STORE.update_room(match.group(1), **body)
    if room is None:
        return {"error": "stanza sconosciuta"}, 404
    if "members" in body:
        room = STORE.set_room_members(match.group(1), body["members"] or [])
    _announce_rooms()
    return {"room": room}


@route("DELETE", "/api/rooms/([a-f0-9]+)")
def _delete_room(match, _body, _query):
    STORE.delete_room(match.group(1))
    _announce_rooms()
    return {"deleted": match.group(1)}


@route("POST", "/api/rooms/([a-f0-9]+)/say")
def _room_say(match, body, _query):
    text = (body.get("text") or "").strip()
    if not text:
        return {"error": "messaggio vuoto"}, 400
    result = HUB.room_say(match.group(1), text)
    if body.get("thenTurn"):
        HUB.room_turn(match.group(1), body.get("speakers"), body.get("rounds") or 1)
    return (result, 400) if result.get("error") else result


@route("POST", "/api/rooms/([a-f0-9]+)/turn")
def _room_turn(match, body, _query):
    result = HUB.room_turn(match.group(1), body.get("speakers"),
                           body.get("rounds") or 1)
    return (result, 400) if result.get("error") else result


@route("POST", "/api/rooms/([a-f0-9]+)/stop")
def _room_stop(match, _body, _query):
    return HUB.stop_room(match.group(1))


@route("POST", "/api/jobs/([a-f0-9]+)/stop")
def _job_stop(match, _body, _query):
    return HUB.stop(match.group(1))


@route("POST", "/api/threads/clear")
def _clear(_match, body, _query):
    thread = body.get("thread") or ""
    if not thread:
        return {"error": "manca il thread"}, 400
    STORE.clear_thread(thread)
    publish({"kind": "cleared", "thread": thread})
    return {"cleared": thread}


@route("GET", "/api/models")
def _models(_match, _body, query):
    """The models an endpoint actually offers, asked to the endpoint itself."""
    provider = (query.get("provider") or [""])[0]
    base = (query.get("baseUrl") or [""])[0]
    if provider == "ollama":
        url = (base or providers.DEFAULT_BASE["ollama"]).rstrip("/") + "/api/tags"
        try:
            import urllib.request
            with urllib.request.urlopen(url, timeout=4) as response:
                data = json.loads(response.read().decode("utf-8", "replace"))
            return {"models": [m.get("name") for m in data.get("models") or []]}
        except Exception as error:                    # noqa: BLE001
            return {"models": [], "error": str(error)}
    return {"models": []}


# ------------------------------------------------------------- handler

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "AgentHub"

    def log_message(self, *_args) -> None:
        pass

    # -- verbs

    def do_GET(self) -> None:      # noqa: N802
        path, query = self._split()
        if path in ("/", "/index.html"):
            self._page()
            return
        if path == "/events":
            if (query.get("token") or [""])[0] != TOKEN:
                self._json({"error": "token mancante o errato"}, 403)
                return
            self._events()
            return
        self._dispatch("GET", path, query, {})

    def do_POST(self) -> None:     # noqa: N802
        path, query = self._split()
        self._dispatch("POST", path, query, self._body())

    def do_PATCH(self) -> None:    # noqa: N802
        path, query = self._split()
        self._dispatch("PATCH", path, query, self._body())

    def do_DELETE(self) -> None:   # noqa: N802
        path, query = self._split()
        self._dispatch("DELETE", path, query, {})

    # -- plumbing

    def _split(self):
        parsed = urllib.parse.urlparse(self.path)
        return parsed.path, urllib.parse.parse_qs(parsed.query)

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, json.JSONDecodeError):
            return {}

    def _authorised(self) -> bool:
        origin = self.headers.get("Origin")
        if origin and not (origin.startswith("http://127.0.0.1")
                           or origin.startswith("http://localhost")):
            return False
        header = self.headers.get("X-Hub-Token") or ""
        if header == TOKEN:
            return True
        bearer = self.headers.get("Authorization") or ""
        return bearer.replace("Bearer ", "").strip() == TOKEN

    def _dispatch(self, method: str, path: str, query: dict, body: dict) -> None:
        if not self._authorised():
            self._json({"error": "token mancante o errato: usa l'intestazione"
                                 " X-Hub-Token, la trovi in data/token.txt"}, 403)
            return
        for verb, pattern, function in ROUTES:
            if verb != method:
                continue
            match = pattern.match(path)
            if not match:
                continue
            try:
                result = function(match, body, query)
            except Exception as error:                # noqa: BLE001 - answered, not crashed
                self._json({"error": f"{type(error).__name__}: {error}"}, 500)
                return
            if isinstance(result, tuple):
                self._json(result[0], result[1])
            else:
                self._json(result)
            return
        self._json({"error": "rotta sconosciuta: " + method + " " + path}, 404)

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _page(self) -> None:
        try:
            page = PAGE_FILE.read_text(encoding="utf-8")
        except OSError as error:
            self._json({"error": "pagina non trovata: " + str(error)}, 500)
            return
        body = page.replace("__HUB_TOKEN__", TOKEN).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _events(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        channel: queue.Queue = queue.Queue(maxsize=256)
        with SUBSCRIBERS_LOCK:
            SUBSCRIBERS.append(channel)
        try:
            self._send(json.dumps(snapshot(), ensure_ascii=False))
            while True:
                try:
                    message = channel.get(timeout=15)
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    continue
                self._send(message)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with SUBSCRIBERS_LOCK:
                if channel in SUBSCRIBERS:
                    SUBSCRIBERS.remove(channel)

    def _send(self, payload: str) -> None:
        self.wfile.write(b"data: " + payload.encode("utf-8") + b"\n\n")
        self.wfile.flush()


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    server.daemon_threads = True
    print("AgentHub su http://localhost:" + str(PORT))
    print("Token API (anche in data/token.txt): " + TOKEN)
    print("Protezione dei segreti: " + secret_protection())
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
