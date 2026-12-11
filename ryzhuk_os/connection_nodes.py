"""Tabella dei nodi della mappa delle connessioni (spec mappa delle connessioni, sezione 3).

Un nodo e' un punto di collegamento esterno; piu' uscite della tabella delle uscite
(`docs/superpowers/specs/2026-12-09-progetti-uscite.md`, ID `A*`/`B*`) possono finire nello
stesso nodo. Il nodo si ricava dal punto di chiamata (`node_for`), mai dall'URL.
Solo dati e funzioni pure: nessun import di rete, archivio o connettori. Un test confronta
questa tabella con quella delle uscite e fallisce se un'uscita nuova non ha nodo.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .contracts.connection_map import NODE_ID

__all__ = ["NODES", "REMOVED_EXITS", "NodeSpec", "instance_id", "node_for", "unknown_id"]


@dataclass(frozen=True)
class NodeSpec:
    node_id: str  # per i nodi a istanze e' il prefisso ("provider", "mcp")
    name: str
    group: str
    exits: tuple[str, ...]  # ID della tabella delle uscite
    sends: str  # «cosa esce»: descrizione fissa per tipo di uscita, mai il contenuto
    receives: str
    on_when: str  # regola di accensione (letta da MC4)
    per_instance: bool = False
    measurable: bool = True


NODES: tuple[NodeSpec, ...] = (
    NodeSpec(
        "provider",
        "Provider con chiave",
        "modelli",
        ("A1", "A5", "A6"),
        "prompt e messaggi della conversazione, testo dell'editor per i suggerimenti,"
        " testo da vettorizzare",
        "risposte del modello, suggerimenti e vettori",
        "c'e' una chiave collegata per il provider",
        per_instance=True,
    ),
    NodeSpec(
        "ollama",
        "Ollama locale",
        "modelli",
        ("A1", "A4", "A7", "A8", "A9"),
        "prompt e messaggi per il modello locale, prompt di prova e di valutazione,"
        " testo da vettorizzare",
        "risposte del modello locale e vettori",
        "ultimo contatto e ultimo esito registrati dal misuratore, senza chiamate di rete",
    ),
    NodeSpec(
        "agents-cli",
        "Agenti CLI e browser",
        "agenti",
        ("A2", "A3"),
        "prompt della conversazione verso la CLI o la pagina web dell'agente",
        "risposte dell'agente (traffico della CLI non misurabile)",
        "un agente terminal o browser e' configurato",
        measurable=False,
    ),
    NodeSpec(
        "mcp",
        "Connettore MCP",
        "strumenti",
        ("B1", "B2"),
        "argomenti degli strumenti MCP scelti dal modello",
        "risultati degli strumenti",
        "il connettore e' avviato",
        per_instance=True,
    ),
    NodeSpec(
        "mcp-server",
        "Server MCP di Ryzhuk OS",
        "strumenti",
        ("B3",),
        "risposte a chi chiama da fuori: agenti, stanze, conversazioni cercate",
        "richieste di chi chiama da fuori",
        "ci sono richieste da fuori",
    ),
    NodeSpec(
        "assistant",
        "Assistente locale",
        "locale",
        ("B4",),
        "richieste al processo dell'assistente (solo 127.0.0.1)",
        "risposte e flusso di eventi dell'assistente",
        "il processo risponde",
    ),
    NodeSpec(
        "telegram",
        "Telegram",
        "canali",
        ("B5",),
        "risposte degli agenti al capo",
        "messaggi e conferme di Telegram",
        "token e canale configurati",
    ),
    NodeSpec(
        "alerts",
        "Avvisi (webhook, ntfy, Pushover, posta)",
        "canali",
        ("B6",),
        "testo degli avvisi",
        "conferme dei servizi di avviso",
        "almeno un canale di avviso",
    ),
    NodeSpec(
        "otlp",
        "Telemetria OTLP",
        "osservabilita",
        ("B8",),
        "span di telemetria (nomi e tempi)",
        "conferme del raccoglitore",
        "endpoint configurato",
    ),
    NodeSpec(
        "a2a",
        "Agenti A2A",
        "agenti",
        ("B9",),
        "messaggi agli agenti A2A",
        "risposte degli agenti A2A",
        "una carta A2A salvata",
    ),
    NodeSpec(
        "shell",
        "Shell e comandi degli agenti",
        "locale",
        ("B10", "B11"),
        "comandi di shell e del terminale degli agenti",
        "uscita dei comandi (traffico di rete dei comandi non misurabile)",
        "un terminale o un comando in corso",
        measurable=False,
    ),
    NodeSpec(
        "desktop",
        "Desktop (mouse e tastiera)",
        "locale",
        ("B12",),
        "testo e tasti verso l'applicazione in primo piano",
        "esito delle azioni",
        "permessi mouse e tastiera non spenti",
    ),
    NodeSpec(
        "sso",
        "Accesso SSO",
        "servizi",
        ("B13",),
        "credenziali del client OAuth e codice di accesso",
        "token di accesso",
        "SSO configurato",
    ),
)

REMOVED_EXITS: dict[str, str] = {"B7": "ganci in uscita tolti (G1, #63)"}

_PER_INSTANCE = {nodo.node_id for nodo in NODES if nodo.per_instance}
_SINGLE = {uscita: nodo.node_id for nodo in NODES if not nodo.per_instance for uscita in nodo.exits}
_INSTANCE_EXITS = {"A1": "provider", "A5": "provider", "A6": "provider", "B1": "mcp", "B2": "mcp"}
_NOT_ALLOWED = re.compile(r"[^a-z0-9_-]")
_MAX = 64
_HASH = 8


def instance_id(prefix: str, name: str) -> str:
    """Id di un nodo a istanze: "provider:anthropic", "mcp:my-server-v2-<hash8>".

    Il nome si normalizza (minuscole, ogni carattere non ammesso diventa `-`, taglio); se
    cambia, si aggiungono 8 esadecimali del suo sha256, cosi' nomi diversi danno id diversi.
    """
    if prefix not in _PER_INSTANCE:
        raise ValueError(f"prefisso senza istanze: {prefix!r}")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("nome dell'istanza vuoto")
    pulito = _NOT_ALLOWED.sub("-", name.lower())
    if pulito != name or len(pulito) > _MAX:
        impronta = hashlib.sha256(name.encode("utf-8")).hexdigest()[:_HASH]
        pulito = f"{pulito[: _MAX - _HASH - 1]}-{impronta}"
    risultato = f"{prefix}:{pulito}"
    if not NODE_ID.fullmatch(risultato):  # difesa: non deve succedere
        raise ValueError(f"id di nodo non valido: {risultato!r}")
    return risultato


def unknown_id(n: int) -> str:
    """Id opaco di un nodo sconosciuto: il dominio non entra mai nell'id."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError("serve un numero intero non negativo")
    return f"unknown-{n}"


def node_for(exit_id: str, instance: str = "") -> str:
    """Nodo di un'uscita, risolto dal punto di chiamata (per A1 dal provider della chiamata)."""
    if exit_id in REMOVED_EXITS:
        raise ValueError(f"uscita tolta: {exit_id}")
    prefisso = _INSTANCE_EXITS.get(exit_id)
    if prefisso is not None:
        if not instance:
            raise ValueError(f"l'uscita {exit_id} vuole l'istanza (provider o connettore)")
        if exit_id == "A1" and instance.strip().lower() == "ollama":
            return "ollama"
        return instance_id(prefisso, instance)
    try:
        return _SINGLE[exit_id]
    except KeyError:
        raise ValueError(f"uscita sconosciuta: {exit_id!r}") from None
