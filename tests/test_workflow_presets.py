import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase, _temp_store  # noqa: E402

from ryzhuk_os import workflows  # noqa: E402
from ryzhuk_os.workflows import InvalidGraph, list_presets, validate  # noqa: E402


def _graph(**overrides):
    graph = {"nodes": [{"id": "a", "type": "agent", "agentId": "agente"}], "edges": []}
    graph.update(overrides)
    return graph


class TestWorkflowPresets(unittest.TestCase):
    def test_the_library_offers_four_presets(self):
        presets = list_presets()
        self.assertEqual(len(presets), 4)
        ids = {p["id"] for p in presets}
        self.assertIn("programmazione", ids)
        self.assertIn("ricerca", ids)
        self.assertIn("grafica", ids)
        self.assertIn("gestione-uffici", ids)
        self.assertTrue(all(p["name"] and p["description"] for p in presets))


class TestTypedNodeValidation(unittest.TestCase):
    def test_a_node_with_retry_and_timeout_is_valid(self):
        graph = _graph(
            nodes=[
                {
                    "id": "a",
                    "type": "agent",
                    "agentId": "x",
                    "retry": 1,
                    "timeout": 30.0,
                }
            ]
        )
        validate(graph)

    def test_a_negative_retry_is_refused(self):
        with self.assertRaises(InvalidGraph):
            validate(
                _graph(
                    nodes=[{"id": "a", "type": "agent", "agentId": "x", "retry": -1}]
                )
            )

    def test_a_non_integer_retry_is_refused(self):
        with self.assertRaises(InvalidGraph):
            validate(
                _graph(
                    nodes=[{"id": "a", "type": "agent", "agentId": "x", "retry": "due"}]
                )
            )

    def test_a_negative_timeout_is_refused(self):
        with self.assertRaises(InvalidGraph):
            validate(
                _graph(
                    nodes=[{"id": "a", "type": "agent", "agentId": "x", "timeout": -5}]
                )
            )

    def test_a_negative_budget_is_refused(self):
        with self.assertRaises(InvalidGraph):
            validate(_graph(budget=-1))

    def test_a_positive_budget_is_valid(self):
        validate(_graph(budget=10.0))


class _ScriptedHub:
    """Un motore finto che risponde a copione: un passo per chiamata, per agente.

    Un passo e' un dizionario: `text` e `cost` (risposta registrata come farebbe
    il motore vero), `error` (l'errore del provider, che il motore vero lascia
    come messaggio nel filo), `raise` (un'eccezione), `hold` (secondi di attesa;
    con `deaf` non si lascia fermare da stop()).
    """

    def __init__(self, store):
        self.store = store
        self.plan: dict[str, list[dict]] = {}
        self.calls: list[str] = []
        self.stopped: list[str] = []
        self._busy: dict[str, threading.Event] = {}
        self.room_turns = 0

    def say_to_agent_now(self, agent_id, text):
        step = self.plan[agent_id].pop(0) if self.plan.get(agent_id) else {"text": "ok"}
        self.calls.append(text)
        thread = "agent:" + agent_id
        if step.get("hold"):
            cancel = threading.Event()
            self._busy[thread] = cancel
            (
                cancel.wait(step["hold"])
                if not step.get("deaf")
                else time.sleep(step["hold"])
            )
            self._busy.pop(thread, None)
        if step.get("raise"):
            raise RuntimeError(step["raise"])
        if step.get("error"):
            self.store.add_message(
                thread, "error", "Dora", step["error"], agent_id=agent_id
            )
            return {"agentId": agent_id, "text": "vecchia risposta"}
        self.store.add_message(
            thread,
            "agent",
            "Dora",
            step.get("text", "ok"),
            agent_id=agent_id,
            cost_usd=step.get("cost", 0.0),
        )
        return {"agentId": agent_id, "text": step.get("text", "ok")}

    def running_jobs(self):
        return [{"id": t, "thread": t} for t in self._busy]

    def stop(self, job_id):
        self.stopped.append(job_id)
        if job_id in self._busy:
            self._busy[job_id].set()

    def room_turn_now(self, room_id, rounds=1):
        self.room_turns += 1
        return rounds


def _chain(agent_id, count=1, **node_fields):
    nodes = [
        {
            "id": f"n{i}",
            "type": "agent",
            "agentId": agent_id,
            "text": f"passo {i}",
            **node_fields,
        }
        for i in range(count)
    ]
    edges = [{"from": f"n{i}", "to": f"n{i + 1}"} for i in range(count - 1)]
    return {"nodes": nodes, "edges": edges}


class TestWorkflowExecutionControls(unittest.TestCase):
    """`retry`, `timeout` e `budget`: dichiarati nel grafo, ora anche rispettati."""

    def setUp(self):
        self.store = _temp_store()
        self.agent = self.store.add_agent(name="Dora")["id"]
        self.hub = _ScriptedHub(self.store)
        self.events: list[dict] = []

    def run_graph(self, graph):
        validate(graph)
        return workflows.Run(self.store, self.hub, self.events.append, graph).run()

    def test_a_retry_that_succeeds_on_the_second_attempt(self):
        self.hub.plan[self.agent] = [
            {"error": "provider giu'"},
            {"text": "fatto", "cost": 0.01},
        ]
        result = self.run_graph(_chain(self.agent, retry=2))
        self.assertEqual(result["state"], "finito")
        self.assertEqual(len(self.hub.calls), 2)
        failed, done = result["log"]
        self.assertEqual((failed["failed"], failed["attempt"]), ("provider giu'", 1))
        # un tentativo caduto non e' un errore del flusso
        self.assertNotIn("error", failed)
        self.assertEqual((done["text"], done["attempt"]), ("fatto", 2))
        self.assertEqual(done["costUsd"], 0.01)
        self.assertIn("ms", done)
        retried = [
            e
            for e in self.events
            if e.get("status") == "in corso" and e.get("attempt") == 2
        ]
        self.assertEqual(len(retried), 1)
        self.assertIn("tentativo 2 di 3", retried[0]["text"])
        self.assertEqual(self.events[-1]["state"], "finito")

    def test_exhausted_retries_fail_the_node_and_the_run(self):
        self.hub.plan[self.agent] = [
            {"error": "no"},
            {"raise": "boom"},
            {"error": "ancora no"},
        ]
        result = self.run_graph(_chain(self.agent, count=2, retry=2))
        self.assertEqual(len(self.hub.calls), 3)  # il secondo nodo non parte
        self.assertEqual(result["state"], "errore")
        self.assertEqual(result["reason"], "ancora no")
        last = result["log"][-1]
        self.assertEqual(
            (last["node"], last["error"], last["attempt"]), ("n0", "ancora no", 3)
        )
        self.assertEqual(
            [r["failed"] for r in result["log"][:-1]], ["no", "RuntimeError: boom"]
        )

    def test_a_timeout_stops_the_node_as_failed_and_cancels_the_work(self):
        self.hub.plan[self.agent] = [{"hold": 5}]
        started = time.monotonic()
        result = self.run_graph(_chain(self.agent, timeout=0.2))
        self.assertLess(time.monotonic() - started, 3)
        self.assertEqual(result["state"], "errore")
        self.assertEqual(result["reason"], "tempo scaduto")
        self.assertEqual(self.hub.stopped, ["agent:" + self.agent])

    def test_a_timed_out_attempt_is_retried_when_it_could_be_stopped(self):
        self.hub.plan[self.agent] = [{"hold": 5}, {"text": "ce l'ho fatta"}]
        result = self.run_graph(_chain(self.agent, retry=1, timeout=0.2))
        self.assertEqual(result["state"], "finito")
        self.assertEqual(result["log"][0]["failed"], "tempo scaduto")
        self.assertEqual(result["log"][1]["text"], "ce l'ho fatta")

    def test_a_timeout_on_work_that_cannot_be_stopped_is_not_retried(self):
        self.hub.plan[self.agent] = [{"hold": 1.5, "deaf": True}, {"text": "mai"}]
        started = time.monotonic()
        result = self.run_graph(_chain(self.agent, retry=2, timeout=0.1))
        self.assertLess(time.monotonic() - started, 1.4)  # non aspetta il lavoro orfano
        self.assertEqual(result["state"], "errore")
        self.assertIn("secondo piano", result["reason"])
        # niente secondo lavoro sullo stesso filo
        self.assertEqual(len(self.hub.calls), 1)

    def test_the_budget_stops_the_run_before_the_next_node(self):
        self.hub.plan[self.agent] = [{"cost": 0.6}, {"cost": 0.6}, {"cost": 0.6}]
        result = self.run_graph({**_chain(self.agent, count=3), "budget": 1.0})
        self.assertEqual(len(self.hub.calls), 2)  # il terzo nodo non parte
        self.assertEqual(result["state"], "budget superato")
        self.assertIn("budget superato", result["reason"])
        self.assertEqual(result["spentUsd"], 1.2)
        self.assertEqual(result["log"][-1]["node"], "n2")
        self.assertIn("budget", result["log"][-1])
        self.assertEqual(self.events[-1]["state"], "budget superato")

    def test_the_budget_also_stops_further_retries(self):
        self.hub.plan[self.agent] = [{"error": "no", "cost": 0.0}, {"text": "x"}]
        # il primo tentativo cade senza costo: il budget non e' toccato e si
        # riprova
        result = self.run_graph({**_chain(self.agent, retry=1), "budget": 1.0})
        self.assertEqual(result["state"], "finito")
        self.hub.calls.clear()
        self.hub.plan[self.agent] = [{"error": "no"}, {"text": "mai"}]
        graph = {**_chain(self.agent, retry=3), "budget": 0.5}
        run = workflows.Run(self.store, self.hub, lambda e: None, graph)
        run.spent = 0.5  # gia' speso prima del nodo
        outcome = run.run()
        self.assertEqual(outcome["state"], "budget superato")
        self.assertEqual(self.hub.calls, [])

    def test_a_flow_without_the_new_fields_behaves_as_before(self):
        self.hub.plan[self.agent] = [{"text": "uno", "cost": 5.0}, {"error": "giu'"}]
        graph = _chain(self.agent, count=3)
        result = self.run_graph(graph)
        # senza retry ne' timeout un errore del provider non ferma il flusso
        # (com'era)...
        self.assertEqual(result["state"], "finito")
        self.assertEqual(len(self.hub.calls), 3)
        self.assertNotIn("reason", result)
        self.assertNotIn("failed", [k for row in result["log"] for k in row])
        # ...e senza budget la spesa non ferma niente
        self.assertEqual(result["log"][0]["text"], "uno")

    def test_an_unguarded_exception_still_propagates(self):
        self.hub.plan[self.agent] = [{"raise": "boom"}]
        with self.assertRaises(RuntimeError):
            self.run_graph(_chain(self.agent))

    def test_a_room_node_honours_retry(self):
        calls = []

        def flaky(room_id, rounds=1):
            calls.append(room_id)
            return 0 if len(calls) == 1 else rounds

        self.hub.room_turn_now = flaky
        graph = {
            "nodes": [{"id": "r", "type": "room", "roomId": "st", "retry": 1}],
            "edges": [],
        }
        result = self.run_graph(graph)
        self.assertEqual(result["state"], "finito")
        self.assertEqual(len(calls), 2)
        self.assertEqual(result["log"][0]["failed"], "la stanza non ha risposto")


class TestWorkflowPresetsRoute(ServerCase):
    def test_the_presets_are_served_with_a_token(self):
        status, body = self.call("GET", "/api/workflows/presets")
        self.assertEqual(status, 200)
        presets = body["presets"]
        self.assertEqual({p["id"] for p in presets}, {p["id"] for p in list_presets()})
        first = presets[0]
        self.assertTrue(first["graph"]["nodes"])
        validate(
            {
                **first["graph"],
                "nodes": [
                    {
                        **n,
                        "agentId": n.get("agentId") or "x",
                        "roomId": n.get("roomId") or "x",
                    }
                    for n in first["graph"]["nodes"]
                ],
            }
        )

    def test_the_presets_are_refused_without_a_token(self):
        status, _ = self.call("GET", "/api/workflows/presets", token=False)
        existing, _ = self.call("GET", "/api/workflows", token=False)
        # la stessa porta delle altre rotte dei flussi
        self.assertEqual(status, existing)
        self.assertIn(status, (401, 403))


if __name__ == "__main__":
    unittest.main()
