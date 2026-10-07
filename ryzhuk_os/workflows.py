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
import time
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
                {
                    "id": "capisci",
                    "type": "agent",
                    "text": "Capisci il compito e proponi un piano",
                },
                {
                    "id": "implementa",
                    "type": "agent",
                    "text": "Implementa la soluzione",
                },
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
                {
                    "id": "raccogli",
                    "type": "agent",
                    "text": "Raccogli le fonti pertinenti",
                },
                {"id": "sintetizza", "type": "agent", "text": "Sintetizza i risultati"},
                {
                    "id": "rivedi",
                    "type": "agent",
                    "text": "Rivedi criticamente la sintesi",
                },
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
                {
                    "id": "approvazione",
                    "type": "approval",
                    "label": "approvo la variante?",
                },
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
                {
                    "id": "assegna",
                    "type": "agent",
                    "text": "Assegna i compiti agli uffici",
                },
                {
                    "id": "esegui",
                    "type": "room",
                    "text": "Fai lavorare la squadra",
                    "rounds": 2,
                },
                {
                    "id": "rendiconta",
                    "type": "agent",
                    "text": "Raccogli gli esiti e riassumi",
                },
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
        if "retry" in node and (
            not isinstance(node["retry"], int) or node["retry"] < 0
        ):
            raise InvalidGraph(f"retry del nodo {
                    node['id']} deve essere un intero non negativo")
        if "timeout" in node and (
            not isinstance(node["timeout"], (int, float)) or node["timeout"] < 0
        ):
            raise InvalidGraph(f"timeout del nodo {
                    node['id']} deve essere un numero non negativo")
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
        # spesa (USD) delle risposte registrate da questa esecuzione
        self.spent = 0.0
        self.reason = (
            ""  # perche' l'esecuzione si e' fermata, quando non e' finita bene
        )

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
        starts = [
            n
            for n in self.graph["nodes"]
            if not any(e["to"] == n["id"] for e in self.edges)
        ]
        return starts[0]

    # -- esecuzione -------------------------------------------------------

    def _emit(self, status: str, text: str = "", **extra) -> None:
        event = {
            "kind": "workflowNode",
            "runId": self.id,
            "nodeId": self.current,
            "status": status,
            "text": (text or "")[:400],
        }
        event.update({k: v for k, v in extra.items() if v not in (None, "", 0, 0.0)})
        self.publish(event)

    # -- tentativi, tempo e spesa dei nodi ----------------------------------

    def _snapshot(self, thread: str) -> dict:
        """Lo stato di un filo prima di una chiamata, per riconoscere cosa e' nuovo dopo."""
        try:
            rows = self.store.messages(thread, 20)
        except (
            Exception
        ):  # noqa: BLE001 - senza filo non si misura, ma non si ferma il flusso
            rows = []
        return {
            "ids": {r["id"] for r in rows},
            "since": max((r["createdAt"] for r in rows), default=0.0),
        }

    def _news(self, thread: str, snap: dict) -> list[dict]:
        try:
            rows = self.store.messages(thread, 600)
        except Exception:  # noqa: BLE001
            return []
        return [
            r
            for r in rows
            if r["id"] not in snap["ids"] and r["createdAt"] >= snap["since"]
        ]

    def _cancel(self, node: dict, thread: str) -> None:
        """Chiede al motore di fermare il lavoro di un nodo scaduto, se sa farlo."""
        try:
            if node["type"] == "room":
                stop_room = getattr(self.hub, "stop_room", None)
                if stop_room:
                    stop_room(node.get("roomId"))
                return
            running = getattr(self.hub, "running_jobs", None)
            stop = getattr(self.hub, "stop", None)
            if running and stop:
                for job in running():
                    if job.get("thread") == thread:
                        stop(job["id"])
        except (
            Exception
        ):  # noqa: BLE001 - l'annullamento e' un tentativo, non una garanzia
            pass

    def _budget_reason(self) -> str:
        """Il motivo per cui il budget del flusso non permette altro lavoro, o ''."""
        budget = self.graph.get("budget")
        if isinstance(budget, (int, float)) and budget > 0 and self.spent >= budget:
            return f"budget superato: spesi ${
                self.spent:.4f} su ${
                float(budget):.4f}"
        return ""

    def _attempt(
        self, node: dict, thread: str, call, timeout: float, guarded: bool
    ) -> dict:
        """Un tentativo: esito, motivo dell'errore, durata e costo delle risposte nuove."""
        snap = self._snapshot(thread)
        started = time.monotonic()
        box: dict = {}

        def work() -> None:
            try:
                box["value"] = call()
            except (
                Exception
            ) as error:  # noqa: BLE001 - un tentativo che cade si puo' ripetere
                box["exc"] = error

        orphan = False
        if timeout > 0:
            worker = threading.Thread(target=work, daemon=True)
            worker.start()
            worker.join(timeout)
            if worker.is_alive():
                self._cancel(node, thread)
                worker.join(1.0)
                orphan = worker.is_alive()
                box = {"timeout": True}
        elif guarded:
            work()
        else:
            # senza retry ne' timeout: si comporta come sempre
            box["value"] = call()
        ms = int((time.monotonic() - started) * 1000)
        news = self._news(thread, snap)
        cost = sum(float(r.get("costUsd") or 0) for r in news if r["role"] == "agent")
        out = {
            "ok": False,
            "reason": "",
            "ms": ms,
            "cost": cost,
            "orphan": orphan,
            "value": None,
        }
        if box.get("timeout"):
            out["reason"] = "tempo scaduto" + (
                " (il lavoro non si e' fermato e resta in esecuzione in secondo piano)"
                if orphan
                else ""
            )
            return out
        if "exc" in box:
            error = box["exc"]
            out["reason"] = f"{type(error).__name__}: {error}"
            return out
        value = box["value"]
        out["value"] = value
        if isinstance(value, dict) and value.get("error"):
            out["reason"] = str(value["error"])
        elif guarded and node["type"] == "room" and not value:
            out["reason"] = "la stanza non ha risposto"
        elif (
            guarded
            and any(r["role"] == "error" for r in news)
            and not any(r["role"] == "agent" for r in news)
        ):
            out["reason"] = next(r["text"] for r in news if r["role"] == "error")
        else:
            out["ok"] = True
        return out

    def _execute(self, node: dict, thread: str, call) -> dict:
        """Esegue un nodo agente/stanza con i suoi `retry` e `timeout`.

        Torna l'ultimo tentativo, con `attempt` (quanti ne sono serviti) e il
        suo `cost` e `ms`; i tentativi caduti restano nel registro, ciascuno
        con i suoi. Un tentativo scaduto e' un tentativo fallito; se il suo
        lavoro non si lascia fermare non si riprova (girerebbero due lavori
        insieme sullo stesso filo). `stopped` e `budget` dicono perche' non si
        e' arrivati in fondo ai tentativi.
        """
        retries = max(0, int(node.get("retry") or 0))
        timeout = float(node.get("timeout") or 0)
        guarded = retries > 0 or timeout > 0
        last: dict = {}
        for attempt in range(1, retries + 2):
            if attempt > 1:
                if self._stop.is_set():
                    return {
                        **last,
                        "attempt": attempt - 1,
                        "stopped": True,
                        "ok": False,
                    }
                reason = self._budget_reason()
                if reason:
                    return {
                        **last,
                        "attempt": attempt - 1,
                        "budget": reason,
                        "ok": False,
                    }
                self._emit("in corso", f"tentativo {attempt} di {
                        retries + 1}", attempt=attempt)
            last = self._attempt(node, thread, call, timeout, guarded)
            self.spent += last["cost"]
            last["attempt"] = attempt
            if last["ok"]:
                return last
            if attempt <= retries and not last["orphan"]:
                self.log.append(
                    {
                        "node": node["id"],
                        "failed": last["reason"],
                        **self._figures(last),
                    }
                )
                continue
            break
        return last

    def _figures(self, out: dict) -> dict:
        """Tentativo, durata e costo di un nodo, per il registro: solo cio' che si sa."""
        figures: dict = {"attempt": out["attempt"], "ms": out["ms"]}
        if out["cost"] > 0:
            figures["costUsd"] = round(out["cost"], 6)
        return figures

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
            if kind in ("agent", "room"):
                reason = self._budget_reason()
                if reason:
                    self.state = "budget superato"
                    self.reason = reason
                    self.log.append({"node": node["id"], "budget": reason})
                    self._emit("interrotto", reason)
                    break
                if kind == "agent":
                    prompt = templates.render(
                        node.get("text") or self.last or "prosegui", self.inputs
                    )
                    out = self._execute(
                        node,
                        "agent:" + node["agentId"],
                        lambda: self.hub.say_to_agent_now(node["agentId"], prompt),
                    )
                else:
                    out = self._execute(
                        node,
                        "room:" + str(node.get("roomId")),
                        lambda: self.hub.room_turn_now(
                            node.get("roomId"), int(node.get("rounds") or 1)
                        ),
                    )
                figures = self._figures(out)
                if out.get("stopped"):
                    self.state = "interrotto"
                    self._emit("interrotto")
                    break
                if out.get("budget"):
                    self.state = "budget superato"
                    self.reason = out["budget"]
                    self.log.append(
                        {"node": node["id"], "budget": out["budget"], **figures}
                    )
                    self._emit("interrotto", out["budget"], **figures)
                    break
                if not out["ok"]:
                    guarded = bool(node.get("retry") or node.get("timeout"))
                    self.last = out["reason"]
                    self.log.append(
                        {"node": node["id"], "error": out["reason"], **figures}
                    )
                    self._emit("errore", out["reason"], **figures)
                    if guarded:
                        self.state = "errore"
                        self.reason = out["reason"]
                    node = None
                elif kind == "agent":
                    self.last = out["value"].get("text", "")
                    self.log.append({"node": node["id"], "text": self.last, **figures})
                    self._emit("fatto", self.last, **figures)
                    node = self._next(node["id"])
                else:
                    turns = out["value"]
                    self.log.append({"node": node["id"], "turns": turns, **figures})
                    self._emit("fatto", f"{turns} interventi", **figures)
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
        done: dict = {
            "kind": "workflowDone",
            "runId": self.id,
            "state": self.state,
            "log": self.log,
        }
        result: dict = {"state": self.state, "log": self.log}
        if self.reason:
            done["reason"] = result["reason"] = self.reason
        if self.spent > 0:
            done["spentUsd"] = result["spentUsd"] = round(self.spent, 6)
        self.publish(done)
        return result
