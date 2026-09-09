"""AgentHub from the terminal - the same API the page uses, without the page.

    python -m agenthub.cli agents
    python -m agenthub.cli add-key --provider deepseek --secret sk-...
    python -m agenthub.cli add --name Ada --kind api --provider deepseek \
        --model deepseek-chat --key <id> --role "rivede il codice" \
        --cap analisi --cap python
    python -m agenthub.cli say <agente> "cosa ne pensi di questo diff?"
    python -m agenthub.cli room-new "Progetto" --member <id> --member <id>
    python -m agenthub.cli room-say <stanza> "partiamo" --turn --rounds 2

The token comes from data/token.txt, so a command works as soon as the server
does; --url and --token override it for a hub on another port.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOKEN_FILE = ROOT / "data" / "token.txt"
DEFAULT_URL = "http://127.0.0.1:8801"


def _token(explicit: str | None) -> str:
    if explicit:
        return explicit
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text(encoding="utf-8").strip()
    return ""


def call(args, method: str, path: str, payload: dict | None = None) -> dict:
    url = args.url.rstrip("/") + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    request.add_header("X-Hub-Token", _token(args.token))
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.loads(response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        raise SystemExit(f"HTTP {error.code}: {detail}")
    except urllib.error.URLError as error:
        raise SystemExit(f"AgentHub non risponde su {args.url}: {error.reason}."
                         " Avvialo con Avvia.cmd.")


def resolve_agent(args, wanted: str) -> dict:
    """An agent by id or by name, so the terminal never needs a hex id."""
    agents = call(args, "GET", "/api/agents")["agents"]
    for agent in agents:
        if agent["id"] == wanted or agent["name"].lower() == wanted.lower():
            return agent
    raise SystemExit("agente non trovato: " + wanted)


def resolve_room(args, wanted: str) -> dict:
    rooms = call(args, "GET", "/api/state")["rooms"]
    for room in rooms:
        if room["id"] == wanted or room["name"].lower() == wanted.lower():
            return room
    raise SystemExit("stanza non trovata: " + wanted)


def follow(args, thread: str, quiet_seconds: float = 3.0,
           max_wait: float = 900.0) -> None:
    """Prints the thread as it grows, and stops when nothing is working on it.

    Silence alone is not the end: a model can think for half a minute before the
    first word. The loop keeps waiting while the hub reports a job on this
    thread, and only then starts counting the quiet seconds.
    """
    seen = {m["id"] for m in call(args, "GET", "/api/messages?thread=" + thread)["messages"]}
    start = last = time.time()
    while time.time() - start < max_wait:
        time.sleep(0.6)
        for message in call(args, "GET", "/api/messages?thread=" + thread)["messages"]:
            if message["id"] in seen:
                continue
            seen.add(message["id"])
            last = time.time()
            mark = {"user": ">", "agent": "<", "error": "!", "system": "*"}.get(
                message["role"], "-")
            print(f"{mark} {message['author']}: {message['text']}")
            if message["tokensOut"]:
                print(f"    ({message['tokensIn']} in, {message['tokensOut']} out,"
                      f" {message['ms']} ms)")
        working = [j for j in call(args, "GET", "/api/state")["jobs"]
                   if j["thread"] == thread]
        if working:
            last = time.time()
        elif time.time() - last >= quiet_seconds:
            return


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agenthub", description="AgentHub dal terminale")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--token", default="")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("agents", help="elenca gli agenti")
    sub.add_parser("rooms", help="elenca le stanze")
    sub.add_parser("keys", help="elenca le credenziali salvate")

    key = sub.add_parser("add-key", help="salva una chiave di un provider")
    key.add_argument("--provider", required=True)
    key.add_argument("--secret", required=True)
    key.add_argument("--label", default="")
    key.add_argument("--base-url", default="")

    add = sub.add_parser("add", help="crea un agente")
    add.add_argument("--name", required=True)
    add.add_argument("--kind", default="api", choices=["api", "terminal", "browser"])
    add.add_argument("--provider", default="")
    add.add_argument("--model", default="")
    add.add_argument("--key", default="", help="id della credenziale")
    add.add_argument("--base-url", default="")
    add.add_argument("--role", default="")
    add.add_argument("--cap", action="append", default=[], help="una capacita' (ripetibile)")
    add.add_argument("--instructions", default="")
    add.add_argument("--param", action="append", default=[],
                     help="chiave=valore fra i parametri, ripetibile")

    remove = sub.add_parser("remove", help="cancella un agente")
    remove.add_argument("agent")

    say = sub.add_parser("say", help="scrive a un agente e attende la risposta")
    say.add_argument("agent")
    say.add_argument("text")
    say.add_argument("--no-follow", action="store_true")

    room = sub.add_parser("room-new", help="crea una stanza")
    room.add_argument("name")
    room.add_argument("--topic", default="")
    room.add_argument("--mode", default="manual", choices=["manual", "round", "auto"])
    room.add_argument("--member", action="append", default=[])

    rsay = sub.add_parser("room-say", help="parla nella stanza")
    rsay.add_argument("room")
    rsay.add_argument("text")
    rsay.add_argument("--turn", action="store_true", help="fai rispondere i membri")
    rsay.add_argument("--rounds", type=int, default=1)
    rsay.add_argument("--no-follow", action="store_true")

    turn = sub.add_parser("room-turn", help="fai parlare la stanza senza dire nulla")
    turn.add_argument("room")
    turn.add_argument("--rounds", type=int, default=1)
    turn.add_argument("--no-follow", action="store_true")

    log = sub.add_parser("log", help="stampa una conversazione")
    log.add_argument("thread", help="agent:<id>, room:<id>, oppure il nome")

    args = parser.parse_args(argv)

    if args.command == "agents":
        for agent in call(args, "GET", "/api/agents")["agents"]:
            state = "pronto" if agent["ready"] else "NON pronto: " + agent["why"]
            print(f"{agent['id']}  {agent['name']:<22} {agent['kind']:<9}"
                  f" {agent['model'] or agent['provider']:<24} {state}")
            if agent["role"]:
                print(f"{'':14}ruolo: {agent['role']}")
            if agent["capabilities"]:
                print(f"{'':14}capacita': {', '.join(agent['capabilities'])}")
        return 0

    if args.command == "rooms":
        state = call(args, "GET", "/api/state")
        names = {a["id"]: a["name"] for a in state["agents"]}
        for room in state["rooms"]:
            members = ", ".join(names.get(m, m) for m in room["members"]) or "vuota"
            print(f"{room['id']}  {room['name']:<24} [{room['mode']}]  {members}")
        return 0

    if args.command == "keys":
        for credential in call(args, "GET", "/api/state")["credentials"]:
            print(f"{credential['id']}  {credential['provider']:<12}"
                  f" {credential['label']:<20} {credential['hint']}"
                  f"  ({credential['protection']})")
        return 0

    if args.command == "add-key":
        result = call(args, "POST", "/api/credentials", {
            "provider": args.provider, "secret": args.secret,
            "label": args.label, "baseUrl": args.base_url})
        print("credenziale " + result["credential"]["id"])
        return 0

    if args.command == "add":
        params = {}
        for pair in args.param:
            if "=" in pair:
                name, value = pair.split("=", 1)
                params[name.strip()] = value.strip()
        result = call(args, "POST", "/api/agents", {
            "name": args.name, "kind": args.kind, "provider": args.provider,
            "model": args.model, "credentialId": args.key, "baseUrl": args.base_url,
            "role": args.role, "capabilities": args.cap,
            "instructions": args.instructions, "params": params})
        agent = result["agent"]
        print(f"agente {agent['id']} ({agent['name']}) — "
              + ("pronto" if agent["ready"] else "NON pronto: " + agent["why"]))
        return 0

    if args.command == "remove":
        agent = resolve_agent(args, args.agent)
        call(args, "DELETE", "/api/agents/" + agent["id"])
        print("cancellato " + agent["name"])
        return 0

    if args.command == "say":
        agent = resolve_agent(args, args.agent)
        call(args, "POST", "/api/agents/" + agent["id"] + "/say", {"text": args.text})
        if not args.no_follow:
            follow(args, "agent:" + agent["id"])
        return 0

    if args.command == "room-new":
        members = [resolve_agent(args, m)["id"] for m in args.member]
        room = call(args, "POST", "/api/rooms", {
            "name": args.name, "topic": args.topic, "mode": args.mode,
            "members": members})["room"]
        print("stanza " + room["id"])
        return 0

    if args.command == "room-say":
        room = resolve_room(args, args.room)
        call(args, "POST", "/api/rooms/" + room["id"] + "/say",
             {"text": args.text, "thenTurn": args.turn, "rounds": args.rounds})
        if args.turn and not args.no_follow:
            follow(args, "room:" + room["id"], quiet_seconds=6.0)
        return 0

    if args.command == "room-turn":
        room = resolve_room(args, args.room)
        call(args, "POST", "/api/rooms/" + room["id"] + "/turn", {"rounds": args.rounds})
        if not args.no_follow:
            follow(args, "room:" + room["id"], quiet_seconds=6.0)
        return 0

    if args.command == "log":
        thread = args.thread
        if not thread.startswith(("agent:", "room:")):
            try:
                thread = "agent:" + resolve_agent(args, thread)["id"]
            except SystemExit:
                thread = "room:" + resolve_room(args, thread)["id"]
        for message in call(args, "GET", "/api/messages?thread=" + thread)["messages"]:
            mark = {"user": ">", "agent": "<", "error": "!", "system": "*"}.get(
                message["role"], "-")
            print(f"{mark} {message['author']}: {message['text']}")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
