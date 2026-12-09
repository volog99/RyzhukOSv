"""Diario a scrittura sicura e feed causale di Weave (SPEC 002 §7, §11).

Il diario e' un file di righe JSON: ogni riga e' scritta e sincronizzata prima
che lo stato in memoria cambi. Una riga finale spezzata da un arresto viene
ignorata al riavvio. Il feed e' l'«outbox» degli eventi: ogni evento ha un
identificativo e una sola volta nel diario, quindi si puo' ritentare la consegna
senza duplicarne il significato. Il modello non riceve token a meta' inferenza:
il supervisore chiama `checkpoint` prima della prossima scrittura o del
prossimo test dipendente. Idea da weave (Apache-2.0), riscritta.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Callable, Iterable

CHECKPOINT_OK = "ok"
CHECKPOINT_REBASE = "rebase_required"
ACTIONS = ("write", "test")


class FeedError(ValueError):
    """Richiesta al feed non valida (messaggio in italiano)."""


class Journal:
    """Diario append-only con sincronizzazione su disco."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def append(self, record: dict) -> None:
        line = json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            data = line.encode("utf-8")
            if self.path.is_file() and self.path.stat().st_size:
                with open(self.path, "rb") as probe:
                    probe.seek(-1, os.SEEK_END)
                    if probe.read(1) != b"\n":
                        data = b"\n" + data  # coda spezzata da un arresto: la riga nuova e' intera
            with open(self.path, "ab") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())

    def read(self) -> list[dict]:
        with self._lock:
            if not self.path.is_file():
                return []
            raw = self.path.read_bytes().decode("utf-8", errors="replace")
        records = []
        for line in raw.splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue  # riga spezzata da un arresto: mai uno stato a meta'
            if isinstance(item, dict):
                records.append(item)
        return records


def _names(value: Iterable[str] | str | None, label: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str) or not isinstance(value, (list, tuple, set, frozenset)):
        raise FeedError(f"{label} e' un elenco di testi")
    return tuple(sorted({str(item).strip() for item in value if str(item).strip()}))


class CausalFeed:
    """Eventi causali, prove di test legate a snapshot e controllo prima di agire."""

    def __init__(self, journal: Journal | None = None) -> None:
        self._journal = journal
        self._lock = threading.RLock()
        self._events: list[dict] = []
        self._delivered: set[str] = set()
        self._runs: dict[str, dict] = {}
        self._seen: dict[str, int] = {}
        for record in journal.read() if journal else []:
            self._apply(record)

    # ---- diario --------------------------------------------------------
    def _apply(self, record: dict) -> None:
        kind = record.get("feed")
        if kind == "event":
            event = record["event"]
            if not any(item["event_id"] == event["event_id"] for item in self._events):
                self._events.append(event)
                for run_id in record.get("run_ids", []):
                    if run_id in self._runs:
                        self._runs[run_id]["valid"] = False
        elif kind == "delivered":
            self._delivered.add(str(record.get("event_id")))
        elif kind == "run":
            self._runs[record["run"]["run_id"]] = record["run"]

    def _write(self, record: dict) -> None:
        if self._journal:
            self._journal.append(record)
        self._apply(record)

    # ---- eventi --------------------------------------------------------
    def symbol_updated(
        self,
        *,
        event_id: str,
        project: str,
        revision: str,
        path: str,
        symbol: str,
        requirements: Iterable[str] = (),
        affected_symbols: Iterable[str] = (),
    ) -> dict:
        """Pubblica `symbol.updated` (§7) e invalida le prove che dipendono dal simbolo.

        Lo stesso `event_id` non crea un secondo evento (retry idempotente).
        """
        event_id = str(event_id or "").strip()
        if not event_id:
            raise FeedError("serve l'identificativo dell'evento")
        with self._lock:
            for event in self._events:
                if event["event_id"] == event_id:
                    return event
            affected = _names(affected_symbols, "i simboli toccati")
            touched = {str(symbol), *affected}
            hit = sorted(
                run_id
                for run_id, run in self._runs.items()
                if run["valid"] and touched & set(run["symbols"])
            )
            event = {
                "event": "symbol.updated",
                "event_id": event_id,
                "seq": len(self._events) + 1,
                "project": str(project),
                "revision": str(revision),
                "path": str(path),
                "symbol": str(symbol),
                "requirements": list(_names(requirements, "i requisiti")),
                "affected_symbols": list(affected),
                "invalidates": hit,
            }
            # un solo record: l'evento e l'invalidazione entrano insieme o per niente
            self._write({"feed": "event", "event": event, "run_ids": hit})
            return event

    def events(self, since: int = 0) -> list[dict]:
        with self._lock:
            return [dict(item) for item in self._events if item["seq"] > since]

    def pending_outbox(self) -> list[dict]:
        with self._lock:
            return [dict(e) for e in self._events if e["event_id"] not in self._delivered]

    def deliver(self, sink: Callable[[dict], None]) -> int:
        """Consegna gli eventi non ancora consegnati; un errore lascia l'evento in coda."""
        sent = 0
        for event in self.pending_outbox():
            try:
                sink(event)
            except Exception:  # noqa: BLE001 - si riprova alla prossima consegna
                break
            with self._lock:
                self._write({"feed": "delivered", "event_id": event["event_id"]})
            sent += 1
        return sent

    # ---- prove di test -------------------------------------------------
    def record_test_run(
        self,
        run_id: str,
        *,
        name: str,
        revision: str,
        symbols: Iterable[str],
        env: str = "",
        executor: str = "",
    ) -> dict:
        """Registra una prova legata a revisione, simboli e ambiente (§16.9).

        Una prova nuova con lo stesso nome sostituisce quelle invalidate.
        """
        run_id, name = str(run_id or "").strip(), str(name or "").strip()
        if not run_id or not name or not str(revision or "").strip():
            raise FeedError("la prova ha identificativo, nome e revisione")
        with self._lock:
            run = {
                "run_id": run_id,
                "name": name,
                "revision": str(revision),
                "symbols": list(_names(symbols, "i simboli")),
                "env": str(env),
                "executor": str(executor),
                "valid": True,
            }
            self._write({"feed": "run", "run": run})
            return dict(run)

    def proof_valid(self, run_id: str, revision: str, env: str = "") -> bool:
        with self._lock:
            run = self._runs.get(run_id)
            return bool(run and run["valid"] and run["revision"] == revision and run["env"] == env)

    def stale_runs(self, symbols: Iterable[str]) -> list[str]:
        """Nomi delle prove invalidate sui simboli dati e non ancora rifatte."""
        wanted = set(_names(symbols, "i simboli"))
        with self._lock:
            redone = {r["name"] for r in self._runs.values() if r["valid"]}
            return sorted(
                {
                    r["name"]
                    for r in self._runs.values()
                    if not r["valid"] and wanted & set(r["symbols"]) and r["name"] not in redone
                }
            )

    # ---- checkpoint dell'agente ---------------------------------------
    def read_snapshot(self, agent_id: str) -> int:
        """L'agente rilegge lo stato: da qui gli eventi nuovi lo riguardano."""
        agent_id = str(agent_id or "").strip()
        if not agent_id:
            raise FeedError("serve l'agente")
        with self._lock:
            self._seen[agent_id] = len(self._events)
            return self._seen[agent_id]

    def checkpoint(self, agent_id: str, action: str, symbols: Iterable[str]) -> dict:
        """Prima di scrivere o testare: se la sua vista e' superata chiede la rilettura."""
        if action not in ACTIONS:
            raise FeedError("l'azione e' write o test")
        wanted = set(_names(symbols, "i simboli"))
        with self._lock:
            since = self._seen.get(str(agent_id), 0)
            stale = [
                e
                for e in self._events
                if e["seq"] > since and wanted & ({e["symbol"], *e["affected_symbols"]})
            ]
            if not stale:
                return {"status": CHECKPOINT_OK, "events": []}
            return {
                "status": CHECKPOINT_REBASE,
                "message": "la tua vista e' superata: rileggi e ricostruisci prima di continuare",
                "events": [dict(e) for e in stale],
            }


def feed_snapshot(feed: CausalFeed) -> dict[str, Any]:
    """Stato leggibile del feed, per la plancia e l'audit."""
    return {"events": feed.events(), "pending": len(feed.pending_outbox())}
