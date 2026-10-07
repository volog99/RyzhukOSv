"""Mettere alla prova i modelli sugli stessi compiti, e guardare il conto.

La domanda pratica di ogni giorno non e' «quale modello e' il migliore», e'
«quale conviene per **questo** lavoro». La risposta non sta in una classifica
pubblicata da qualcuno: sta nei compiti che fai tu davvero, ripetuti da piu'
modelli, con il tempo e il costo misurati.

Il materiale c'e' gia': `valutazione.jsonl`, che Ryzhuk OS scrive da solo
esportando il lavoro svolto. Ogni riga e' un compito vero con la risposta che
allora aveva funzionato. Qui quei compiti si rifanno, uno per uno, con gli
agenti che scegli, e alla fine esce una tabella:

    agente   risposte   falliti   secondi medi   costo totale

Cosa **non** fa: non giudica la qualita' della risposta. Un modello che
risponde sempre e non dice niente di utile qui sembra perfetto. Il segnale e'
quello misurabile — ha risposto, quanto ci ha messo, quanto e' costato — e la
lettura resta tua. Dire il contrario sarebbe vendere un giudizio che nessun
numero qui dentro contiene.
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from .hub import compose_identity

MAX_TASKS = 50  # oltre, una prova diventa una spesa

# RFC-009 SS3.5 (T-018c1): categoria dichiarata di una prova. Un run senza tipo
# (creato prima di questo incarico) migra a 'general', mai inventato.
EVAL_TYPES = (
    "coding",
    "rag",
    "tool",
    "workflow",
    "memory",
    "voice",
    "ui",
    "autonomy",
    "general",
)


def load_tasks(path: Path, limit: int = 10) -> list[str]:
    """I compiti da `valutazione.jsonl`, i piu' recenti per primi."""
    path = Path(path)
    if not path.exists():
        return []
    tasks: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        task = (row.get("compito") or "").strip()
        if task:
            tasks.append(task)
    return tasks[-min(int(limit or 10), MAX_TASKS) :]


def summarise(rows: list[dict]) -> list[dict]:
    """Una riga per agente: quante ne ha fatte, quanto ci ha messo, quanto costa,
    e — se un giudice ha dato un punteggio — quanto vale in media."""
    by_agent: dict[str, dict] = {}
    for row in rows:
        entry = by_agent.setdefault(
            row["agent"],
            {
                "agent": row["agent"],
                "model": row.get("model", ""),
                "tasks": 0,
                "answered": 0,
                "failed": 0,
                "ms": 0,
                "costUsd": 0.0,
                "scoreSum": 0.0,
                "graded": 0,
                "annotated": 0,
            },
        )
        entry["tasks"] += 1
        if row["answered"]:
            entry["answered"] += 1
        else:
            entry["failed"] += 1
        entry["ms"] += int(row.get("ms") or 0)
        entry["costUsd"] += float(row.get("costUsd") or 0)
        if isinstance(row.get("score"), (int, float)):
            entry["scoreSum"] += float(row["score"])
            entry["graded"] += 1
        if row.get("humanScore") is not None:
            entry["annotated"] += 1
    out: list[dict] = []
    for entry in by_agent.values():
        done = max(entry["answered"], 1)
        entry["msAvg"] = int(entry["ms"] / done)
        entry["costUsd"] = round(entry["costUsd"], 6)
        if entry["graded"]:
            entry["scoreAvg"] = round(entry["scoreSum"] / entry["graded"], 2)
        out.append(entry)

    def _rank(entry: dict) -> tuple:
        score = entry.get("scoreAvg")
        return (
            -(score if score is not None else -1),
            -entry["answered"],
            entry["msAvg"],
        )

    return sorted(out, key=_rank)


def grade_prompt(answer: str, criteria: str) -> str:
    """La richiesta che va al giudice: un punteggio e la sua motivazione."""
    rubric = (criteria or "").strip() or "una risposta utile, corretta e completa"
    return (
        "Valuta la risposta qui sotto su una scala da 0 a 10.\n\n"
        f"Criterio: {rubric}\n\n"
        f"Risposta da valutare:\n{answer}\n\n"
        "Rispondi con il solo punteggio (un numero fra 0 e 10) seguito da una"
        " motivazione breve. Esempio: «7 - buona, ma manca un dettaglio»."
    )


def parse_grade(text: str) -> dict:
    """Dal testo del giudice: il punteggio (0-10) e il suo commento.

    Robustezza prima di tutto: un giudice che non rispetta il formato non deve
    far cadere la prova. Se il numero non si trova, il punteggio resta assente.
    """
    text = (text or "").strip()
    score = None
    match = re.search(r"\b(\d{1,2}(?:[.,]\d+)?)\s*/\s*10\b", text)
    if match:
        score = float(match.group(1).replace(",", "."))
    if score is None:
        for token in re.findall(r"-?\d+(?:[.,]\d+)?", text):
            try:
                value = float(token.replace(",", "."))
            except ValueError:
                continue
            if 0 <= value <= 10:
                score = value
                break
    return {"score": score, "comment": text[:400]}


def grade(answer: str, criteria: str, judge: dict, hub, thread: str) -> dict:
    """Un giudice (un agente) valuta una risposta contro la rubrica, da 0 a 10."""
    job = hub.ask(
        judge,
        compose_identity(judge),
        [{"role": "user", "content": [{"text": grade_prompt(answer, criteria)}]}],
        thread,
    )
    return parse_grade(job.text or "")


class Run:
    """Una prova: gli stessi compiti, piu' agenti, un filo per lasciarne traccia."""

    def __init__(
        self,
        store,
        hub,
        publish,
        tasks: list[str],
        agents: list[dict],
        judge: dict | None = None,
        criteria: str = "",
        eval_type: str = "general",
    ) -> None:
        self.store = store
        self.hub = hub
        self.publish = publish
        self.tasks = tasks[:MAX_TASKS]
        self.agents = agents
        self.judge = judge
        self.criteria = criteria
        self.eval_type = eval_type if eval_type in EVAL_TYPES else "general"
        self.row = store.add_evaluation(
            len(self.tasks), [a["name"] for a in agents], self.eval_type
        )
        self.id = self.row["id"]
        self.thread = "valutazione:" + self.id
        self.details: list[dict] = []
        self.running = True

    def _one(self, agent: dict, task: str) -> dict:
        started = time.time()
        job = self.hub.ask(
            agent,
            compose_identity(agent),
            [{"role": "user", "content": [{"text": task}]}],
            self.thread,
        )
        elapsed = int((time.time() - started) * 1000)
        answered = bool((job.text or "").strip())
        last: dict = next(
            (
                m
                for m in reversed(self.store.messages(self.thread, 400))
                if m.get("agentId") == agent["id"]
            ),
            {},
        )
        result = {
            "agent": agent["name"],
            "model": agent.get("model", ""),
            "task": task[:160],
            "answered": answered,
            "ms": elapsed,
            "costUsd": float(last.get("costUsd") or 0),
            "why": "" if answered else "nessuna risposta",
        }
        if self.judge and answered:
            try:
                verdict = grade(
                    job.text or "", self.criteria, self.judge, self.hub, self.thread
                )
                result["score"] = verdict["score"]
                result["comment"] = verdict["comment"]
                result["judge"] = self.judge["name"]
            except Exception as error:  # noqa: BLE001
                result["judge"] = self.judge["name"]
                result["comment"] = f"giudizio non riuscito: {error}"
        return result

    def run(self) -> dict:
        for agent in self.agents:
            for task in self.tasks:
                if not self.running:
                    break
                try:
                    self.details.append(self._one(agent, task))
                except Exception as error:  # noqa: BLE001
                    self.details.append(
                        {
                            "agent": agent["name"],
                            "model": agent.get("model", ""),
                            "task": task[:160],
                            "answered": False,
                            "ms": 0,
                            "costUsd": 0.0,
                            "why": f"{type(error).__name__}: {error}",
                        }
                    )
                self.store.update_evaluation(self.id, self.details)
                self.publish(
                    {"kind": "evaluation", "evaluation": self.store.evaluation(self.id)}
                )
        state = "finita" if self.running else "interrotta"
        self.store.update_evaluation(self.id, self.details, state)
        final = self.store.evaluation(self.id)
        self.publish({"kind": "evaluation", "evaluation": final})
        return final


def start(
    store,
    hub,
    publish,
    tasks: list[str],
    agents: list[dict],
    judge: dict | None = None,
    criteria: str = "",
    eval_type: str = "general",
) -> dict:
    """Fa partire la prova su un filo a parte e risponde subito."""
    if not tasks:
        return {
            "error": "nessun compito: scegli un dataset o esporta il materiale (valutazione.jsonl)"
        }
    if not agents:
        return {"error": "nessun agente da mettere alla prova"}
    if eval_type not in EVAL_TYPES:
        return {"error": "eval_type sconosciuto: " + eval_type}
    run = Run(
        store,
        hub,
        publish,
        tasks,
        agents,
        judge=judge,
        criteria=criteria,
        eval_type=eval_type,
    )
    threading.Thread(target=run.run, daemon=True).start()
    return {
        "evaluationId": run.id,
        "thread": run.thread,
        "tasks": len(run.tasks),
        "agents": [a["name"] for a in agents],
        "judge": judge["name"] if judge else "",
        "evalType": run.eval_type,
    }
