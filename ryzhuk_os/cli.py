"""Ryzhuk OS from the terminal - the same API the page uses, without the page.

    python -m ryzhuk_os.cli agents
    python -m ryzhuk_os.cli add-key --provider deepseek --secret sk-...
    python -m ryzhuk_os.cli add --name Ada --kind api --provider deepseek \
        --model deepseek-chat --key <id> --role "rivede il codice" \
        --cap analisi --cap python
    python -m ryzhuk_os.cli say <agente> "cosa ne pensi di questo diff?"
    python -m ryzhuk_os.cli room-new "Progetto" --member <id> --member <id>
    python -m ryzhuk_os.cli room-say <stanza> "partiamo" --turn --rounds 2

The token comes from data/token.txt, so a command works as soon as the server
does; --url and --token override it for a hub on another port.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import httpx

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
    try:
        response = httpx.request(
            method,
            url,
            json=payload,
            headers={"X-Hub-Token": _token(args.token)},
            timeout=120,
        )
    except httpx.HTTPError as error:
        raise SystemExit(f"Ryzhuk OS non risponde su {
                args.url}: {error}. Avvialo con Avvia.cmd.")
    if response.status_code >= 400:
        raise SystemExit(f"HTTP {response.status_code}: {response.text}")
    return response.json()


def _typed(value: str):
    """Numbers and booleans written on a command line are still numbers.

    `--param timeoutSeconds=30` has to arrive as 30, not as "30": the provider
    compares it as a number and a string would quietly become the default.
    """
    lowered = value.lower()
    if lowered in ("true", "si", "yes"):
        return True
    if lowered in ("false", "no"):
        return False
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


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


def follow(
    args, thread: str, quiet_seconds: float = 3.0, max_wait: float = 900.0
) -> None:
    """Prints the thread as it grows, and stops when nothing is working on it.

    Silence alone is not the end: a model can think for half a minute before the
    first word. The loop keeps waiting while the hub reports a job on this
    thread, and only then starts counting the quiet seconds.
    """
    seen = {
        m["id"] for m in call(args, "GET", "/api/messages?thread=" + thread)["messages"]
    }
    start = last = time.time()
    while time.time() - start < max_wait:
        time.sleep(0.6)
        for message in call(args, "GET", "/api/messages?thread=" + thread)["messages"]:
            if message["id"] in seen:
                continue
            seen.add(message["id"])
            last = time.time()
            mark = {"user": ">", "agent": "<", "error": "!", "system": "*"}.get(
                message["role"], "-"
            )
            print(f"{mark} {message['author']}: {message['text']}")
            if message["tokensOut"]:
                print(f"    ({
                        message['tokensIn']} in, {
                        message['tokensOut']} out," f" {
                        message['ms']} ms)")
        working = [
            j for j in call(args, "GET", "/api/state")["jobs"] if j["thread"] == thread
        ]
        if working:
            last = time.time()
        elif time.time() - last >= quiet_seconds:
            return


def _bundle_command(args) -> int:
    """`ryzhuk-os bundle keygen|export` (T-030): opera in locale, senza passare dall'hub HTTP."""
    import json
    import sqlite3
    import subprocess
    import threading

    from ryzhuk_os import division_bundle as bundle_lib
    from ryzhuk_os.contract_store import ContractRepository
    from ryzhuk_os.contracts.work_order import Office
    from ryzhuk_os.promotion import ApprovalToken
    from ryzhuk_os.store import BUSY_TIMEOUT, DB_PATH

    if args.bundle_command == "keygen":
        _private_key, public_key = bundle_lib.ensure_keypair()
        print(bundle_lib.public_key_pem(public_key))
        return 0

    models = json.loads(Path(args.models).read_text(encoding="utf-8"))
    evaluation = json.loads(Path(args.evaluation).read_text(encoding="utf-8"))
    costs = json.loads(Path(args.costs).read_text(encoding="utf-8"))
    intake_instructions = Path(args.intake).read_text(encoding="utf-8").strip()

    try:
        office = Office(args.origin)
        roles = bundle_lib.roles_from_office(office, models)
        origin_id = "office-" + office.value
    except ValueError:
        try:
            agents = call(args, "GET", "/api/agents")["agents"]
        except SystemExit as error:
            raise SystemExit(
                f"'{args.origin}' non e' un ufficio noto e l'hub non risponde per cercarlo"
                f" come agente: {error}"
            ) from error
        agent = next(
            (
                a
                for a in agents
                if a["id"] == args.origin or a["name"].lower() == args.origin.lower()
            ),
            None,
        )
        if agent is None:
            raise SystemExit("ufficio o agente sconosciuto: " + args.origin)
        roles = bundle_lib.roles_from_agent(agent, models)
        origin_id = "agent-" + agent["id"]

    commit = (
        subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        ).stdout.strip()
        or "unknown"
    )
    try:
        import importlib.metadata as metadata

        os_version = metadata.version("ryzhuk-os")
    except Exception:  # noqa: BLE001 - pacchetto non installato in modalita' editabile
        os_version = "0.0.0"

    if args.bundle_command == "preview":
        bundle = bundle_lib.compose_bundle(
            division=args.division,
            version=args.version,
            origin_id=origin_id,
            os_version=os_version,
            os_commit=commit,
            roles=roles,
            intake_instructions=intake_instructions,
            golden_path=args.golden,
            evaluation=evaluation,
            costs=costs,
            migration_note=args.migration_note or None,
            created_at=args.now,
        )
        bundle["approved_by"] = args.approved_by
        bundle["approved_at"] = args.now
        content_hash = bundle_lib.compute_content_hash(bundle)
        print("content_hash da far approvare:", content_hash)
        print(
            "(usa lo stesso --now e lo stesso id in 'bundle export --approval-token'"
            " --approval-hash " + content_hash + ")"
        )
        return 0

    token = ApprovalToken(
        id=args.approval_token,
        artifact_hash=args.approval_hash,
        expires_at=args.approval_expires,
    )
    try:
        bundle, report = bundle_lib.export_bundle(
            division=args.division,
            version=args.version,
            origin_id=origin_id,
            os_version=os_version,
            os_commit=commit,
            roles=roles,
            intake_instructions=intake_instructions,
            golden_path=args.golden,
            evaluation=evaluation,
            costs=costs,
            approval_token=token,
            out_path=args.out,
            migration_note=args.migration_note or None,
            now=args.now or None,
        )
    except bundle_lib.GateError as error:
        raise SystemExit(str(error))

    for name, check in report.checks.items():
        print(
            f"  {name}: OK - {check['detail']}"
            if check["ok"]
            else f"  {name}: KO - {check['detail']}"
        )

    conn = sqlite3.connect(str(DB_PATH), timeout=BUSY_TIMEOUT)
    conn.row_factory = sqlite3.Row
    try:
        repo = ContractRepository(conn, threading.Lock())
        revision = bundle_lib.register_bundle(bundle, repo)
    finally:
        conn.close()

    print("bundle scritto in:", args.out)
    print("content_hash:", bundle["content_hash"])
    print("registrato nel contract_store, revisione", revision)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ryzhuk-os", description="Ryzhuk OS dal terminale"
    )
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--token", default="")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("agents", help="elenca gli agenti")
    sub.add_parser("rooms", help="elenca le stanze")
    sub.add_parser("keys", help="elenca le credenziali salvate")

    key_parser = sub.add_parser("add-key", help="salva una chiave di un provider")
    key_parser.add_argument("--provider", required=True)
    key_parser.add_argument("--secret", required=True)
    key_parser.add_argument("--label", default="")
    key_parser.add_argument("--base-url", default="")

    add = sub.add_parser("add", help="crea un agente")
    add.add_argument("--name", required=True)
    add.add_argument("--kind", default="api", choices=["api", "terminal", "browser"])
    add.add_argument("--provider", default="")
    add.add_argument("--model", default="")
    add.add_argument("--key", default="", help="id della credenziale")
    add.add_argument("--base-url", default="")
    add.add_argument("--role", default="")
    add.add_argument(
        "--cap", action="append", default=[], help="una capacita' (ripetibile)"
    )
    add.add_argument("--instructions", default="")
    add.add_argument(
        "--param",
        action="append",
        default=[],
        help="chiave=valore fra i parametri, ripetibile",
    )

    edit = sub.add_parser("set", help="modifica un agente gia' creato")
    edit.add_argument("agent")
    edit.add_argument("--name", default=None)
    edit.add_argument("--model", default=None)
    edit.add_argument("--role", default=None)
    edit.add_argument("--instructions", default=None)
    edit.add_argument("--base-url", default=None)
    edit.add_argument("--key", default=None, help="id della credenziale")
    edit.add_argument(
        "--cap",
        action="append",
        default=None,
        help="sostituisce le capacita' (ripetibile)",
    )
    edit.add_argument(
        "--param",
        action="append",
        default=[],
        help="chiave=valore da aggiungere ai parametri, ripetibile",
    )
    edit.add_argument("--enabled", choices=["si", "no"], default=None)

    remove = sub.add_parser("remove", help="cancella un agente")
    remove.add_argument("agent")

    say = sub.add_parser("say", help="scrive a un agente e attende la risposta")
    say.add_argument("agent")
    say.add_argument("text")
    say.add_argument("--no-follow", action="store_true")

    room_parser = sub.add_parser("room-new", help="crea una stanza")
    room_parser.add_argument("name")
    room_parser.add_argument("--topic", default="")
    room_parser.add_argument(
        "--mode", default="manual", choices=["manual", "round", "auto"]
    )
    room_parser.add_argument("--member", action="append", default=[])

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

    mission = sub.add_parser("mission", help="affida un obiettivo a un capo")
    mission.add_argument("objective")
    mission.add_argument("--boss", required=True, help="nome o id dell'agente capo")
    mission.add_argument(
        "--max-agents", type=int, default=0, help="tetto di agenti (0 = nessun limite)"
    )
    mission.add_argument(
        "--max-rounds", type=int, default=0, help="tetto di mosse (0 = nessun limite)"
    )
    mission.add_argument(
        "--max-room-rounds",
        type=int,
        default=0,
        help="giri di stanza per mossa (0 = nessun limite)",
    )
    mission.add_argument(
        "--timeout",
        type=float,
        default=0.0,
        help="secondi di attesa per una risposta (0 = nessun limite)",
    )
    mission.add_argument(
        "--max-depth",
        type=int,
        default=0,
        help="profondita' massima dei sub-capi (0 = nessun limite)",
    )
    mission.add_argument(
        "--allow-terminal",
        action="store_true",
        help="permette al capo di creare agenti che eseguono comandi",
    )
    mission.add_argument("--allow-browser", action="store_true")
    mission.add_argument("--no-follow", action="store_true")

    route_cmd = sub.add_parser(
        "route", help="chiedi al router a quale modello girare il testo"
    )
    route_cmd.add_argument("text")
    route_cmd.add_argument("--router", default="", help="nome o id dell'agente router")

    sub.add_parser("costs", help="quanto e' costato, per agente e per giorno")
    arena_cmd = sub.add_parser(
        "arena", help="la classifica Elo degli agenti, dalle scelte fatte"
    )
    arena_cmd.add_argument(
        "--modelli",
        action="store_true",
        help="classifica per modello invece che per agente",
    )

    otel = sub.add_parser("otel-export", help="invia le tracce a un collettore OTLP")
    otel.add_argument(
        "--url",
        dest="endpoint",
        required=True,
        help="endpoint OTLP/HTTP, es. http://localhost:4318",
    )
    otel.add_argument("--limit", type=int, default=50)

    data_parser = sub.add_parser(
        "export-dataset", help="esporta il lavoro svolto come materiale per i modelli"
    )
    data_parser.add_argument(
        "--kinds", default="", help="quali file: sft,strumenti,preferenze,valutazione"
    )

    sub.add_parser("panel", help="mostra il pannello: poteri, limiti, freno")

    allow = sub.add_parser(
        "allow", help="accende, spegne o mette in «chiede» un potere"
    )
    allow.add_argument("capability")
    allow.add_argument("state", choices=["off", "ask", "on", "come-generale"])
    allow.add_argument("--agent", default="", help="solo per questo agente")

    knob = sub.add_parser("set-limit", help="cambia un limite del pannello")
    knob.add_argument("key")
    knob.add_argument("value")

    brake = sub.add_parser("stop-all", help="ferma tutti gli agenti (o li riprende)")
    brake.add_argument("--resume", action="store_true")

    audit = sub.add_parser("audit", help="il registro di cosa hanno fatto gli agenti")
    audit.add_argument("--limit", type=int, default=30)

    sub.add_parser("servers", help="elenca i connettori MCP")

    srv = sub.add_parser("server-add", help="configura un connettore MCP")
    srv.add_argument("--name", required=True)
    # `--command` non puo' finire in `args.command`: li' ci sta gia' il nome
    # del sottocomando, e l'opzione lo sovrascriverebbe.
    srv.add_argument(
        "--command",
        dest="start_command",
        required=True,
        help="come si avvia, es. 'npx -y @modelcontextprotocol/server-filesystem /progetti'",
    )
    srv.add_argument(
        "--env",
        action="append",
        default=[],
        help="CHIAVE=valore per l'ambiente del server, ripetibile",
    )
    srv.add_argument("--cwd", default="")

    tools_cmd = sub.add_parser(
        "server-tools", help="accende un connettore e ne elenca gli strumenti"
    )
    tools_cmd.add_argument("server")

    drop = sub.add_parser("server-remove", help="toglie un connettore")
    drop.add_argument("server")

    mem = sub.add_parser("memory", help="cosa ricorda un agente")
    mem.add_argument("agent")
    mem.add_argument("--remember", default="", help="aggiunge un appunto")
    mem.add_argument("--archive", default="", help="aggiunge una riga d'archivio")
    mem.add_argument(
        "--forget", default="", help="toglie cio' che contiene questo testo"
    )

    kadd = sub.add_parser(
        "knowledge-add", help="carica un file nella conoscenza condivisa"
    )
    kadd.add_argument(
        "file", help="percorso del file da leggere (pdf, docx, txt, immagine...)"
    )
    kadd.add_argument(
        "--title", default="", help="titolo del documento (default: nome del file)"
    )

    king = sub.add_parser(
        "knowledge-ingest", help="scarica una pagina web nella conoscenza condivisa"
    )
    king.add_argument("url", help="indirizzo da scaricare")
    king.add_argument(
        "--title", default="", help="titolo del documento (default: l'indirizzo)"
    )

    cm = sub.add_parser(
        "code-memory",
        help="RYZHUK Code Memory: reindicizza o cerca pezzi riusabili (T-009)",
    )
    cm.add_argument("action", choices=["reindex", "find"])
    cm.add_argument(
        "query", nargs="?", default="", help="testo da cercare (solo con find)"
    )
    cm.add_argument("--type", default="")
    cm.add_argument("--status", default="")
    cm.add_argument("--language", default="")
    cm.add_argument("--framework", default="")

    sub.add_parser("a2a-cards", help="le card A2A degli agenti locali")

    a2a_send = sub.add_parser(
        "a2a-send", help="manda un messaggio a un agente A2A esterno"
    )
    a2a_send.add_argument(
        "url", help="endpoint della card (es. http://host:port/api/a2a/rpc)"
    )
    a2a_send.add_argument("text")

    sub.add_parser("mcp-server", help="endpoint e strumenti del server MCP")

    evaluate = sub.add_parser(
        "valuta", help="rifa' gli stessi compiti con piu' agenti e confronta"
    )
    evaluate.add_argument("agent", nargs="+", help="gli agenti da mettere alla prova")
    evaluate.add_argument(
        "--compiti",
        type=int,
        default=5,
        help="quanti compiti prendere da valutazione.jsonl",
    )
    evaluate.add_argument(
        "--chiedi",
        action="append",
        default=[],
        help="un compito scritto da te (ripetibile); se c'e', valutazione.jsonl non viene letto",
    )
    evaluate.add_argument(
        "--dataset",
        default="",
        help="l'id di un dataset salvato (pannello «Valutazione»)",
    )
    evaluate.add_argument(
        "--judge", default="", help="un agente che da' un punteggio a ogni risposta"
    )

    log = sub.add_parser("log", help="stampa una conversazione")
    log.add_argument("thread", help="agent:<id>, room:<id>, oppure il nome")

    export = sub.add_parser("export-thread", help="salva una conversazione in Markdown")
    export.add_argument("thread", help="agent:<id>, room:<id>, oppure il nome")
    export.add_argument("--out", default="", help="file di destinazione")

    sub.add_parser("backup", help="copia i dati in una cartella datata")
    restore = sub.add_parser("restore", help="ripristina i dati da un backup")
    restore.add_argument("folder")

    sub.add_parser("recipes", help="elenca le ricette di agenti pronte")
    recipe_cmd = sub.add_parser(
        "recipe-add", help="crea un agente da una ricetta pronta"
    )
    recipe_cmd.add_argument("key")
    recipe_cmd.add_argument("--provider", default="")
    recipe_cmd.add_argument("--model", default="")
    recipe_cmd.add_argument("--credential", default="", help="id della credenziale")

    desktop_cmd = sub.add_parser(
        "desktop", help="apre Ryzhuk OS in una finestra nativa (serve PySide6)"
    )
    desktop_cmd.add_argument(
        "--no-spawn", action="store_true", help="non avviare il server se e' spento"
    )

    bundle_cmd = sub.add_parser(
        "bundle", help="esporta e firma un bundle di divisione (T-030, RFC-010 SS4.2)"
    )
    bundle_sub = bundle_cmd.add_subparsers(dest="bundle_command", required=True)
    bundle_sub.add_parser(
        "keygen",
        help="genera (al primo uso) la chiave del bundle e stampa solo la chiave pubblica",
    )
    bexport = bundle_sub.add_parser(
        "export", help="compone, verifica col Gate, firma e registra il bundle"
    )
    bexport.add_argument(
        "origin",
        help="slug ufficio (direction|web|design|strategy|content) o id/nome agente",
    )
    bexport.add_argument(
        "--division", required=True, help="slug della divisione sul sito"
    )
    bexport.add_argument("--version", required=True, help="SemVer del bundle")
    bexport.add_argument("--golden", required=True, help="file JSONL dei casi golden")
    bexport.add_argument(
        "--evaluation", required=True, help="file JSON con l'ultima valutazione"
    )
    bexport.add_argument(
        "--costs", required=True, help="file JSON con i costi misurati per driver"
    )
    bexport.add_argument(
        "--intake", required=True, help="file di testo con le istruzioni di intake"
    )
    bexport.add_argument(
        "--models",
        required=True,
        help="file JSON {pm|generator|critic: {simple,medium,complex: provider/modello}}",
    )
    bexport.add_argument(
        "--approval-token", required=True, help="id del token di approvazione"
    )
    bexport.add_argument(
        "--approval-hash",
        required=True,
        help="hash del contenuto approvato dal proprietario",
    )
    bexport.add_argument(
        "--approval-expires", required=True, help="scadenza ISO8601 del token"
    )
    bexport.add_argument("--out", required=True, help="file bundle.json in uscita")
    bexport.add_argument("--migration-note", default="")
    bexport.add_argument(
        "--now",
        default="",
        help="istante ISO8601 congelato (created_at/approved_at); di norma uguale a"
        " quello usato per 'bundle preview' quando si genera il token",
    )

    bpreview = bundle_sub.add_parser(
        "preview",
        help="calcola il content_hash da far approvare al proprietario, senza firmare ne' scrivere nulla",
    )
    for target in (bpreview,):
        target.add_argument("origin")
        target.add_argument("--division", required=True)
        target.add_argument("--version", required=True)
        target.add_argument("--golden", required=True)
        target.add_argument("--evaluation", required=True)
        target.add_argument("--costs", required=True)
        target.add_argument("--intake", required=True)
        target.add_argument("--models", required=True)
        target.add_argument("--migration-note", default="")
        target.add_argument(
            "--approved-by", required=True, help="id del token che poi firmera' export"
        )
        target.add_argument(
            "--now", required=True, help="istante ISO8601 da congelare per l'export"
        )

    args = parser.parse_args(argv)

    if args.command == "bundle":
        return _bundle_command(args)

    if args.command == "agents":
        for agent in call(args, "GET", "/api/agents")["agents"]:
            state = "pronto" if agent["ready"] else "NON pronto: " + agent["why"]
            print(
                f"{agent['id']}  {agent['name']:<22} {agent['kind']:<9}"
                f" {agent['model'] or agent['provider']:<24} {state}"
            )
            if agent["role"]:
                print(f"{'':14}ruolo: {agent['role']}")
            if agent["capabilities"]:
                print(f"{'':14}capacita': {', '.join(agent['capabilities'])}")
        return 0

    if args.command == "rooms":
        state = call(args, "GET", "/api/state")
        names = {a["id"]: a["name"] for a in state["agents"]}
        for room in state["rooms"]:
            member_names = (
                ", ".join(names.get(m, m) for m in room["members"]) or "vuota"
            )
            print(f"{room['id']}  {room['name']:<24} [{room['mode']}]  {member_names}")
        return 0

    if args.command == "keys":
        for credential in call(args, "GET", "/api/state")["credentials"]:
            print(
                f"{credential['id']}  {credential['provider']:<12}"
                f" {credential['label']:<20} {credential['hint']}"
                f"  ({credential['protection']})"
            )
        return 0

    if args.command == "add-key":
        result = call(
            args,
            "POST",
            "/api/credentials",
            {
                "provider": args.provider,
                "secret": args.secret,
                "label": args.label,
                "baseUrl": args.base_url,
            },
        )
        print("credenziale " + result["credential"]["id"])
        return 0

    if args.command == "add":
        params = {}
        for pair in args.param:
            if "=" in pair:
                name, value = pair.split("=", 1)
                params[name.strip()] = _typed(value.strip())
        result = call(
            args,
            "POST",
            "/api/agents",
            {
                "name": args.name,
                "kind": args.kind,
                "provider": args.provider,
                "model": args.model,
                "credentialId": args.key,
                "baseUrl": args.base_url,
                "role": args.role,
                "capabilities": args.cap,
                "instructions": args.instructions,
                "params": params,
            },
        )
        agent = result["agent"]
        print(
            f"agente {agent['id']} ({agent['name']}) — "
            + ("pronto" if agent["ready"] else "NON pronto: " + agent["why"])
        )
        return 0

    if args.command == "set":
        agent = resolve_agent(args, args.agent)
        body: dict = {}
        for flag, field in (
            ("name", "name"),
            ("model", "model"),
            ("role", "role"),
            ("instructions", "instructions"),
            ("base_url", "baseUrl"),
            ("key", "credentialId"),
        ):
            value = getattr(args, flag)
            if value is not None:
                body[field] = value
        if args.cap is not None:
            body["capabilities"] = args.cap
        if args.enabled is not None:
            body["enabled"] = args.enabled == "si"
        if args.param:
            # I parametri si aggiungono a quelli che l'agente ha gia': chi
            # cambia il timeout non vuole perdere il comando.
            params = dict(agent.get("params") or {})
            for pair in args.param:
                if "=" in pair:
                    name, value = pair.split("=", 1)
                    params[name.strip()] = _typed(value.strip())
            body["params"] = params
        if not body:
            print("niente da cambiare")
            return 1
        updated = call(args, "PATCH", "/api/agents/" + agent["id"], body)["agent"]
        print(
            f"aggiornato {updated['name']} — "
            + ("pronto" if updated["ready"] else "NON pronto: " + updated["why"])
        )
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
        room = call(
            args,
            "POST",
            "/api/rooms",
            {
                "name": args.name,
                "topic": args.topic,
                "mode": args.mode,
                "members": members,
            },
        )["room"]
        print("stanza " + room["id"])
        return 0

    if args.command == "room-say":
        room = resolve_room(args, args.room)
        call(
            args,
            "POST",
            "/api/rooms/" + room["id"] + "/say",
            {"text": args.text, "thenTurn": args.turn, "rounds": args.rounds},
        )
        if args.turn and not args.no_follow:
            follow(args, "room:" + room["id"], quiet_seconds=6.0)
        return 0

    if args.command == "room-turn":
        room = resolve_room(args, args.room)
        call(
            args, "POST", "/api/rooms/" + room["id"] + "/turn", {"rounds": args.rounds}
        )
        if not args.no_follow:
            follow(args, "room:" + room["id"], quiet_seconds=6.0)
        return 0

    if args.command == "mission":
        boss = resolve_agent(args, args.boss)
        payload = {
            "boss": boss["id"],
            "objective": args.objective,
            "maxAgents": args.max_agents,
            "maxRounds": args.max_rounds,
            "maxRoomRounds": args.max_room_rounds,
            "actionTimeout": args.timeout,
            "maxDepth": args.max_depth,
            "allowTerminal": args.allow_terminal,
            "allowBrowser": args.allow_browser,
        }
        started = call(args, "POST", "/api/missions", payload)
        limits = started["limits"]
        agents = "senza tetto" if not limits["maxAgents"] else str(limits["maxAgents"])
        rounds = "senza tetto" if not limits["maxRounds"] else str(limits["maxRounds"])
        print(
            f"missione {started['missionId']} affidata a {boss['name']}"
            f" — agenti: {agents}, mosse: {rounds}"
            + (
                ", con agenti da riga di comando permessi"
                if limits["allowTerminal"]
                else ""
            )
        )
        if not args.no_follow:
            follow(args, started["thread"], quiet_seconds=20.0)
        return 0

    if args.command == "route":
        payload = {"text": args.text}
        if args.router:
            payload["router"] = resolve_agent(args, args.router)["id"]
        data = call(args, "POST", "/api/route", payload)
        if data.get("error"):
            print("errore: " + data["error"])
            return 1
        print(f"{data['provider']}/{data['model']} ({data['reason']}):")
        print(data["text"])
        return 0

    if args.command == "costs":
        data = call(args, "GET", "/api/costs")
        table = data["byAgent"]
        if not table:
            print("nessuna risposta ancora: niente da contare")
            return 0
        print(
            f"{'agente':<18}{'modello':<24}{'risposte':>9}{'in':>12}"
            f"{'out':>10}{'da cache':>10}{'costo $':>12}  fonte"
        )
        for row in table:
            print(
                f"{row['name'][:17]:<18}{(row['model'] or row['provider'])[:23]:<24}"
                f"{row['replies']:>9}{row['tokensIn']:>12,}{row['tokensOut']:>10,}"
                f"{row['cacheRead']:>10,}{row['costUsd']:>12.4f}  "
                + ", ".join(row["sources"] or ["-"])
            )
        total = sum(r["costUsd"] for r in table)
        print(f"{
                'TOTALE':<18}{
                '':<24}{
                '':>9}{
                    '':>12}{
                        '':>10}{
                            '':>10}{
                                total:>12.4f}")
        state = data.get("pricing") or {}
        print(
            f"\nlistino del {state.get('asOf')}"
            + (
                f", piu' {state['downloaded']} modelli scaricati da OpenRouter"
                if state.get("downloaded")
                else ""
            )
            + (
                f" · {data['unpriced']} risposte senza prezzo"
                if data.get("unpriced")
                else ""
            )
        )
        return 0

    if args.command == "arena":
        kind = "model" if getattr(args, "modelli", False) else "agent"
        data = call(args, "GET", "/api/arena?kind=" + kind)
        rows = data.get("ratings") or []
        if not rows:
            print("nessun confronto deciso ancora: l'arena e' vuota")
            print("usa il pulsante «confronto» e scegli il vincitore")
            return 0
        if kind == "model":
            print(
                f"{'#':<3}{'modello':<30}{'rating':>9}{'partite':>9}"
                f"{'vittorie':>10}{'sconfitte':>11}"
            )
            for index, row in enumerate(rows, 1):
                name = f"{
                    row.get('provider') or ''}/{
                    row['model'] or row['name']}"
                print(
                    f"{index:<3}{name[:29]:<30}{row['rating']:>9.0f}"
                    f"{row['matches']:>9}{row['wins']:>10}{row['losses']:>11}"
                )
        else:
            print(
                f"{'#':<3}{'agente':<22}{'rating':>9}{'partite':>9}"
                f"{'vittorie':>10}{'sconfitte':>11}  modello"
            )
            for index, row in enumerate(rows, 1):
                model = row["model"] or row["provider"] or "-"
                print(
                    f"{index:<3}{row['name'][:21]:<22}{row['rating']:>9.0f}"
                    f"{row['matches']:>9}{row['wins']:>10}{row['losses']:>11}"
                    f"  {model[:28]}"
                )
        return 0

    if args.command == "otel-export":
        result = call(
            args,
            "POST",
            "/api/otel/export",
            {"endpoint": args.endpoint, "limit": args.limit},
        )
        print(f"inviate {
                result['sent']} span a {
                result['endpoint']} (HTTP {
                result['status']})")
        return 0

    if args.command == "export-dataset":
        kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
        result = call(args, "POST", "/api/dataset/export", {"kinds": kinds or None})
        print("scritto in " + result["folder"])
        for kind, count in result["counts"].items():
            print(f"  {kind:<14} {count} righe")
        if result["sources"]:
            print("\nda quali modelli:")
            for source, count in sorted(result["sources"].items(), key=lambda r: -r[1]):
                print(f"  {source:<28} {count}")
        print("\nleggi MANIFESTO.md prima di usarlo")
        return 0

    if args.command == "panel":
        data = call(args, "GET", "/api/panel")
        print(
            ("TUTTO FERMO" if data["paused"] else "in funzione")
            + f" · speso oggi ${data['spentToday']:.3f}"
        )
        if data["waiting"]:
            print("\nIN ATTESA DI PERMESSO")
            for row in data["waiting"]:
                print(f"  {
                        row['agentName']} → {
                        row['label']}: {
                        row['detail']}")
        print("\nPOTERI (generale)")
        for row in data["capabilities"]:
            state = data["global"][row["key"]]
            mark = {"off": "·", "ask": "?", "on": "✓"}.get(state, " ")
            print(
                f"  {mark} {row['key']:<20} {state:<5} {row['label']}"
                + ("" if row["ready"] else "  [non disponibile]")
            )
        print("\nLIMITI")
        for row in data["settings"]:
            print(f"    {row['key']:<22} {row['value']}")
        if data["proposals"]:
            print("\nPROPOSTE DI MODIFICA")
            for row in data["proposals"][:5]:
                print(f"    {row['id']}  {row['state']:<10} {row['path']}")
        return 0

    if args.command == "allow":
        payload = {
            "key": args.capability,
            "state": None if args.state == "come-generale" else args.state,
        }
        if args.agent:
            payload["agent"] = resolve_agent(args, args.agent)["id"]
        call(args, "POST", "/api/permissions", payload)
        print(
            f"{args.capability} → {args.state}"
            + (f" (solo {args.agent})" if args.agent else " (per tutti)")
        )
        return 0

    if args.command == "set-limit":
        value = _typed(args.value)
        answer = call(args, "POST", "/api/settings", {"key": args.key, "value": value})
        print(f"{args.key} = {answer['value']}")
        return 0

    if args.command == "stop-all":
        call(args, "POST", "/api/settings", {"key": "pausa", "value": not args.resume})
        print("tutti gli agenti ripresi" if args.resume else "tutto fermo")
        return 0

    if args.command == "audit":
        rows = call(args, "GET", f"/api/audit?limit={args.limit}")["audit"]
        if not rows:
            print("registro vuoto")
            return 0
        for row in rows:
            when = time.strftime("%H:%M:%S", time.localtime(row["at"]))
            print(
                f"{when}  {row['agentName'] or '—':<14} {row['kind']:<16}"
                f" {row['outcome']:<10} {row['detail'][:60]}"
            )
        return 0

    if args.command == "servers":
        rows = call(args, "GET", "/api/servers")["servers"]
        if not rows:
            print("nessun connettore configurato")
            return 0
        for row in rows:
            state = (
                "acceso"
                if row["running"]
                else ("spento" if row["enabled"] else "disattivato")
            )
            print(
                f"{row['id']}  {row['name']:<20} {state:<12} {len(row['tools'])} strumenti"
            )
            print(f"{'':<14}{row['command']}")
            if row["envKeys"]:
                print(f"{'':<14}ambiente: {', '.join(row['envKeys'])}")
            if row["why"]:
                print(f"{'':<14}! {row['why']}")
        return 0

    if args.command == "server-add":
        env = {}
        for pair in args.env:
            if "=" in pair:
                key, value = pair.split("=", 1)
                env[key.strip()] = value.strip()
        made = call(
            args,
            "POST",
            "/api/servers",
            {
                "name": args.name,
                "command": args.start_command,
                "env": env,
                "cwd": args.cwd,
            },
        )["server"]
        print(f"connettore {
                made['id']} ({
                made['name']}) configurato; provalo con server-tools")
        return 0

    if args.command == "server-tools":
        rows = call(args, "GET", "/api/servers")["servers"]
        found = [r for r in rows if args.server in (r["id"], r["name"])]
        if not found:
            print("connettore sconosciuto: " + args.server)
            return 1
        answer = call(args, "POST", f"/api/servers/{found[0]['id']}/probe")
        if answer.get("error"):
            print("non risponde: " + answer["error"])
            return 1
        for tool in answer["tools"]:
            description = " ".join((tool.get("description") or "").split())[:100]
            print(f"- {tool['name']}: {description}")
        return 0

    if args.command == "server-remove":
        rows = call(args, "GET", "/api/servers")["servers"]
        found = [r for r in rows if args.server in (r["id"], r["name"])]
        if not found:
            print("connettore sconosciuto: " + args.server)
            return 1
        call(args, "DELETE", "/api/servers/" + found[0]["id"])
        print("tolto " + found[0]["name"])
        return 0

    if args.command == "memory":
        agent = resolve_agent(args, args.agent)
        if args.remember:
            call(
                args,
                "POST",
                "/api/memories",
                {"agent": agent["id"], "text": args.remember},
            )
        if args.archive:
            call(
                args,
                "POST",
                "/api/memories",
                {"agent": agent["id"], "text": args.archive, "kind": "archivio"},
            )
        if args.forget:
            gone = call(
                args,
                "POST",
                "/api/memories/forget",
                {"agent": agent["id"], "text": args.forget},
            )
            print(f"tolte {gone['forgotten']} righe")
        rows = call(args, "GET", "/api/memories?agent=" + agent["id"])["memories"]
        if not rows:
            print(f"{agent['name']} non ricorda nulla")
            return 0
        for row in rows:
            mark = "*" if row["kind"] == "appunto" else "-"
            print(f"{mark} {row['text']}")
        return 0

    if args.command == "knowledge-add":
        result = call(
            args,
            "POST",
            "/api/knowledge/import",
            {"path": args.file, "title": args.title},
        )
        doc = result["document"]
        print(f"caricato «{doc['title']}» ({doc['chunks']} pezzi)")
        return 0

    if args.command == "knowledge-ingest":
        result = call(
            args,
            "POST",
            "/api/knowledge/ingest",
            {"url": args.url, "title": args.title},
        )
        for err in result.get("errors") or []:
            print(f"non scaricato {err['url']}: {err['error']}")
        if not result.get("documents"):
            return 1
        for doc in result["documents"]:
            print(f"ingestito «{doc['title']}» ({doc['chunks']} pezzi)")
        return 0

    if args.command == "code-memory":
        if args.action == "reindex":
            result = call(args, "POST", "/api/code-memory/reindex")
            print(f"indicizzati {
                    result['indexed']}, rimossi {
                    result['removed']}")
            for err in result.get("errors") or []:
                print(f"  ! {err['path']}: {err['error']}")
            return 0
        params = {
            "type": args.type,
            "status": args.status,
            "language": args.language,
            "framework": args.framework,
            "q": args.query,
        }
        query_string = "&".join(f"{k}={v}" for k, v in params.items() if v)
        path = "/api/code-memory/pieces" + (f"?{query_string}" if query_string else "")
        data = call(args, "GET", path)
        candidates = data["candidates"]
        if not candidates:
            print("nessun pezzo trovato")
            return 0
        for cand in candidates:
            print(f"{
                    cand['score']:>3}  {
                    cand['pieceId']:<45} {
                    cand['status']:<10} {
                    cand['name']}")
        return 0

    if args.command == "a2a-cards":
        data = call(args, "GET", "/api/a2a/cards")
        for card in data["agents"]:
            print(f"{card['name']:<22} {card['url']}  {card['description'][:44]}")
        return 0

    if args.command == "a2a-send":
        from ryzhuk_os import a2a

        card = {"url": args.url, "name": "esterno"}
        print(a2a.send_message(card, args.text))
        return 0

    if args.command == "mcp-server":
        data = call(args, "GET", "/api/mcp/status")
        stato = "acceso" if data.get("enabled") else "spento"
        print(f"server MCP: {stato}")
        print(f"endpoint:   {data.get('url')}")
        print("strumenti:  " + ", ".join(data.get("tools") or []))
        print()
        print("Il client deve mandare il token nella richiesta, nell'intestazione")
        print("X-Hub-Token (lo trovi in data/token.txt), e parlare JSON-RPC 2.0:")
        print('  {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}')
        return 0

    if args.command == "valuta":
        eval_agents = [resolve_agent(args, name) for name in args.agent]
        judge_id = ""
        if args.judge:
            judge_id = resolve_agent(args, args.judge)["id"]
        started = call(
            args,
            "POST",
            "/api/evaluations",
            {
                "agentIds": [a["id"] for a in eval_agents],
                "tasks": args.chiedi or None,
                "limit": args.compiti,
                "datasetId": args.dataset or None,
                "judgeId": judge_id or None,
            },
        )
        print(
            f"prova {started['evaluationId']}: {started['tasks']} compiti"
            f" per {len(eval_agents)} agenti. Attendo…"
        )
        while True:
            time.sleep(2)
            data = call(args, "GET", "/api/evaluations/" + started["evaluationId"])
            row = data["evaluation"]
            fatti = len(row["results"])
            atteso = row["tasks"] * len(row["agents"])
            print(f"  {fatti}/{atteso}", end="\r", flush=True)
            if row["state"] != "in corso":
                break
        print(" " * 30)
        print(
            f"{'agente':<22}{'modello':<24}{'risposte':>9}{'falliti':>9}"
            f"{'ms medi':>10}{'voto':>7}{'costo':>12}"
        )
        for line in data["table"]:
            voto = (
                f"{line['scoreAvg']:.2f}" if line.get("scoreAvg") is not None else "-"
            )
            print(
                f"{line['agent']:<22}{(line['model'] or '-'):<24}"
                f"{line['answered']:>9}{line['failed']:>9}"
                f"{line['msAvg']:>10}{voto:>7}{line['costUsd']:>12.4f}"
            )
        if judge_id:
            print("\nIl voto e' la media dei punteggi (0-10) dati dal giudice.")
        else:
            print(
                "\nIl numero dice che ha risposto, quanto ci ha messo e quanto e'"
                " costato.\nLa qualita' della risposta la giudichi tu: qui non"
                " viene misurata (usa --judge per un punteggio automatico)."
            )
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
                message["role"], "-"
            )
            print(f"{mark} {message['author']}: {message['text']}")
        return 0

    if args.command == "export-thread":
        thread = args.thread
        if not thread.startswith(("agent:", "room:")):
            try:
                thread = "agent:" + resolve_agent(args, thread)["id"]
            except SystemExit:
                thread = "room:" + resolve_room(args, thread)["id"]
        rows = call(args, "GET", "/api/messages?thread=" + thread)["messages"]
        lines = ["# Conversazione " + thread, ""]
        for message in rows:
            lines.append("## " + message["author"])
            lines.append("")
            lines.append(message["text"] or "")
            lines.append("")
        out = args.out or (thread.replace(":", "-") + ".md")
        Path(out).write_text("\n".join(lines), encoding="utf-8")
        print(f"scritto {out} ({len(rows)} messaggi)")
        return 0

    if args.command == "backup":
        import shutil

        src = ROOT / "data"
        if not src.exists():
            print("nessuna cartella data/ da copiare")
            return 1
        dst = ROOT / "backup" / time.strftime("%Y%m%d-%H%M%S")
        dst.mkdir(parents=True, exist_ok=True)
        for item in src.iterdir():
            if item.name in ("hub.sqlite3-shm", "hub.sqlite3-wal"):
                continue
            if item.is_file():
                shutil.copy2(item, dst / item.name)
            elif item.is_dir():
                shutil.copytree(item, dst / item.name, dirs_exist_ok=True)
        print("backup in " + str(dst))
        return 0

    if args.command == "restore":
        import shutil

        src = Path(args.folder)
        if not src.exists():
            print("cartella non trovata: " + args.folder)
            return 1
        dst = ROOT / "data"
        dst.mkdir(parents=True, exist_ok=True)
        for item in src.iterdir():
            if item.name in ("hub.sqlite3-shm", "hub.sqlite3-wal"):
                continue
            if item.is_file():
                shutil.copy2(item, dst / item.name)
            elif item.is_dir():
                shutil.copytree(item, dst / item.name, dirs_exist_ok=True)
        print("ripristinato da " + args.folder + " (riavvia il server se era acceso)")
        return 0

    if args.command == "recipes":
        from ryzhuk_os import recipes

        for row in recipes.all_recipes():
            print(f"{row['key']:<14} {row['name']:<14} {row['role']}")
        return 0

    if args.command == "recipe-add":
        from ryzhuk_os import recipes

        row = recipes.recipe(args.key)
        if not row:
            print("ricetta sconosciuta: " + args.key)
            print("disponibili: " + ", ".join(r["key"] for r in recipes.all_recipes()))
            return 1
        agent = call(
            args,
            "POST",
            "/api/agents",
            {
                "name": row["name"],
                "kind": row["kind"],
                "provider": args.provider,
                "model": args.model,
                "credentialId": args.credential,
                "role": row["role"],
                "capabilities": row["capabilities"],
                "instructions": row["instructions"],
            },
        )["agent"]
        print(
            f"agente {agent['id']} ({agent['name']}) — "
            + ("pronto" if agent["ready"] else "NON pronto: " + agent["why"])
        )
        return 0

    if args.command == "desktop":
        from ryzhuk_os import shell

        return shell.run(args.url, spawn=not args.no_spawn)

    return 1


if __name__ == "__main__":
    sys.exit(main())
