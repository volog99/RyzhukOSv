"""Flussi di lavoro: un grafo di nodi eseguito in fila.

Un flusso e' un grafo di nodi — agente, stanza, condizione, approvazione, fine —
uniti da archi. L'esecuzione parte dal nodo senza ingressi e segue gli archi:
un nodo `condition` smista su due uscite («sì» / «no») in base all'ultima
risposta, un nodo `approval` si ferma finche' una persona non decide.

Il modello e' un semplice dizionario:

    {"nodes": [{"id": "n1", "type": "agent", "agentId": "...", "text": "..."},
               ...],
     "edges": [{"from": "n1", "to": "n2", "label": "sì"}, ...]}
"""

from __future__ import annotations

import threading
import uuid

from . import templates

NODE_TYPES = ("agent", "room", "condition", "approval", "end")
YES, NO = "sì", "no"

# Preset pronti: un punto di partenza da riempire con gli agenti veri.
PRESETS: dict[str, dict] = {
    "programmazione": {
        "name": "Programmazione",
        "description": "capisci → implementa → verifica",
        "graph": {
            "nodes": [
                {"id": "capisci", "type": "agent", "text": "Capisci il compito e proponi un piano"},
                {"id": "implementa", "type": "agent", "text": "Implementa la soluzione"},
                {
                    "id": "verifica",
                    "type": "agent",
                    "text": "Verifica con test e revisione",
                    "retry": 1,
                },
            ],
            "edges": [
                {"from": "capisci", "to": "implementa"},
                {"from": "implementa", "to": "verifica"},
            ],
        },
    },
    "ricerca": {
        "name": "Ricerca",
        "description": "raccogli → sintetizza → rivedi",
        "graph": {
            "nodes": [
                {"id": "raccogli", "type": "agent", "text": "Raccogli le fonti pertinenti"},
                {"id": "sintetizza", "type": "agent", "text": "Sintetizza i risultati"},
                {"id": "rivedi", "type": "agent", "text": "Rivedi criticamente la sintesi"},
            ],
            "edges": [
                {"from": "raccogli", "to": "sintetizza"},
                {"from": "sintetizza", "to": "rivedi"},
            ],
        },
    },
    "grafica": {
        "name": "Grafica",
        "description": "bozza → varianti → approvazione",
        "graph": {
            "nodes": [
                {"id": "bozza", "type": "agent", "text": "Prepara una bozza visiva"},
                {"id": "varianti", "type": "agent", "text": "Proponi due varianti"},
                {"id": "approvazione", "type": "approval", "label": "approvo la variante?"},
            ],
            "edges": [
                {"from": "bozza", "to": "varianti"},
                {"from": "varianti", "to": "approvazione"},
            ],
        },
    },
    "gestione-uffici": {
        "name": "Gestione uffici",
        "description": "assegna → esegui → rendiconta",
        "graph": {
            "nodes": [
                {"id": "assegna", "type": "agent", "text": "Assegna i compiti agli uffici"},
                {"id": "esegui", "type": "room", "text": "Fai lavorare la squadra", "rounds": 2},
                {"id": "rendiconta", "type": "agent", "text": "Raccogli gli esiti e riassumi"},
            ],
            "edges": [
                {"from": "assegna", "to": "esegui"},
                {"from": "esegui", "to": "rendiconta"},
            ],
        },
    },
}


def list_presets() -> list[dict]:
    """I preset pronti, con id, nome, descrizione e grafo da riempire."""
    return [
        {
            "id": preset_id,
            "name": preset["name"],
            "description": preset["description"],
            "graph": preset["graph"],
        }
        for preset_id, preset in PRESETS.items()
    ]


class InvalidGraph(ValueError):
    """Il grafo non e' utilizzabile: lo dice chiaro e subito."""


def validate(graph: dict) -> None:
    """Alza InvalidGraph se il grafo non si puo' eseguire."""
    if not isinstance(graph, dict):
        raise InvalidGraph("il flusso deve essere un oggetto")
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise InvalidGraph("nodi e archi devono essere liste")
    ids: set[str] = set()
    for node in nodes:
        if not isinstance(node, dict) or not node.get("id"):
            raise InvalidGraph("ogni nodo deve avere un id")
        if node.get("type") not in NODE_TYPES:
            raise InvalidGraph(f"tipo di nodo sconosciuto: {node.get('type')}")
        if node["id"] in ids:
            raise InvalidGraph(f"nodo duplicato: {node['id']}")
        ids.add(node["id"])
        if node["type"] == "agent" and not node.get("agentId"):
            raise InvalidGraph(f"il nodo {node['id']} non ha un agente")
        if node["type"] == "room" and not node.get("roomId"):
            raise InvalidGraph(f"il nodo {node['id']} non ha una stanza")
        if "retry" in node and (not isinstance(node["retry"], int) or node["retry"] < 0):
            raise InvalidGraph(f"retry del nodo {node['id']} deve essere un intero non negativo")
        if "timeout" in node and (
            not isinstance(node["timeout"], (int, float)) or node["timeout"] < 0
        ):
            raise InvalidGraph(f"timeout del nodo {node['id']} deve essere un numero non negativo")
    for edge in edges:
        if not isinstance(edge, dict) or not edge.get("from") or not edge.get("to"):
            raise InvalidGraph("ogni arco deve avere from e to")
        if edge["from"] not in ids or edge["to"] not in ids:
            raise InvalidGraph("un arco punta a un nodo inesistente")
    budget = graph.get("budget")
    if budget is not None and (not isinstance(budget, (int, float)) or budget < 0):
        raise InvalidGraph("il budget deve essere un numero non negativo")
    starts = [n for n in nodes if not any(e["to"] == n["id"] for e in edges)]
    if not starts:
        raise InvalidGraph("il flusso non ha un punto di partenza")


class Run:
    """Un flusso che sta girando: stato, approvazioni e fermata."""

    def __init__(self, store, hub, publish, graph: dict, inputs=None) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.store = store
        self.hub = hub
        self.publish = publish
        self.graph = graph
        self.inputs = dict(inputs or {})
        self.nodes = {n["id"]: n for n in graph["nodes"]}
        self.edges = graph["edges"]
        self._stop = threading.Event()
        self._approval = threading.Event()
        self._approved = False
        self.state = "in corso"
        self.current = ""
        self.last = ""
        self.log: list[dict] = []

    # -- controlli esterni ------------------------------------------------

    def stop(self) -> None:
        self._stop.set()
        self._approval.set()  # sblocca anche un'approvazione in attesa

    def approve(self, yes: bool) -> None:
        self._approved = yes
        self._approval.set()

    # -- navigazione ------------------------------------------------------

    def _out(self, node_id: str, label: str | None = None) -> list[dict]:
        return [
            e
            for e in self.edges
            if e["from"] == node_id and (label is None or e.get("label") == label)
        ]

    def _next(self, node_id: str, label: str | None = None) -> dict | None:
        out = self._out(node_id, label) or self._out(node_id)
        return self.nodes.get(out[0]["to"]) if out else None

    def _start_node(self) -> dict:
        starts = [n for n in self.graph["nodes"] if not any(e["to"] == n["id"] for e in self.edges)]
        return starts[0]

    # -- esecuzione -------------------------------------------------------

    def _emit(self, status: str, text: str = "") -> None:
        self.publish(
            {
                "kind": "workflowNode",
                "runId": self.id,
                "nodeId": self.current,
                "status": status,
                "text": (text or "")[:400],
            }
        )

    def run(self) -> dict:
        node: dict | None = self._start_node()
        while node:
            if self._stop.is_set():
                self.state = "interrotto"
                self._emit("interrotto")
                break
            self.current = node["id"]
            self._emit("in corso")
            kind = node["type"]
            if kind == "agent":
                prompt = templates.render(node.get("text") or self.last or "prosegui", self.inputs)
                result = self.hub.say_to_agent_now(node["agentId"], prompt)
                if result.get("error"):
                    self.last = result["error"]
                    self.log.append({"node": node["id"], "error": result["error"]})
                    self._emit("errore", result["error"])
                    node = None
                else:
                    self.last = result.get("text", "")
                    self.log.append({"node": node["id"], "text": self.last})
                    self._emit("fatto", self.last)
                    node = self._next(node["id"])
            elif kind == "room":
                turns = self.hub.room_turn_now(node.get("roomId"), int(node.get("rounds") or 1))
                self.log.append({"node": node["id"], "turns": turns})
                self._emit("fatto", f"{turns} interventi")
                node = self._next(node["id"])
            elif kind == "condition":
                value = node.get("value") or ""
                yes = bool(value) and value.lower() in (self.last or "").lower()
                branch = YES if yes else NO
                self.log.append({"node": node["id"], "branch": branch})
                self._emit("fatto", branch)
                node = self._next(node["id"], branch)
            elif kind == "approval":
                self._approval.clear()
                self._approved = False
                self.publish(
                    {
                        "kind": "workflowApproval",
                        "runId": self.id,
                        "nodeId": node["id"],
                        "label": node.get("label") or "proseguo?",
                        "detail": (self.last or "")[:400],
                    }
                )
                self._approval.wait()
                if self._stop.is_set():
                    self.state = "interrotto"
                    self._emit("interrotto")
                    break
                if not self._approved:
                    self.state = "negato"
                    self.log.append({"node": node["id"], "branch": NO})
                    self._emit("negato")
                    node = None
                else:
                    self.log.append({"node": node["id"], "branch": YES})
                    self._emit("approvato")
                    node = self._next(node["id"])
            elif kind == "end":
                self.log.append({"node": node["id"], "done": True})
                self._emit("fatto")
                node = None
        if self.state == "in corso":
            self.state = "finito"
        self.publish(
            {"kind": "workflowDone", "runId": self.id, "state": self.state, "log": self.log}
        )
        return {"state": self.state, "log": self.log}
