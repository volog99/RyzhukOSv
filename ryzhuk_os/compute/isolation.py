"""Isolamento e scheduling multi-agente (Task 12).

Ogni agente riceve workspace, identità, limiti e lock distinti: il broker evita
collisioni tra agenti e associa processi/VM/costi alla missione. Le scritture
conflittuali simultanee sono impedite da lock per workspace, e la coda di
scheduling è fair (FIFO) con limiti per agente.
"""

from __future__ import annotations

from dataclasses import dataclass
from threading import Lock


class WorkspaceConflictError(RuntimeError):
    """Due agenti che tentano di scrivere lo stesso workspace."""


@dataclass
class WorkspaceBinding:
    agent_id: str
    mission_id: str
    workspace: str
    lease_id: str = ""
    limit_cpu: int = 0
    limit_ram_gb: int = 0


class WorkspaceIsolation:
    """Associa agenti a workspace e impedisce scritture conflittuali simultanee."""

    def __init__(self):
        self._bindings: dict[str, WorkspaceBinding] = {}  # agent_id -> binding
        self._locked_workspaces: dict[str, str] = {}  # workspace -> agent_id
        self._lock = Lock()

    def bind(self, binding: WorkspaceBinding) -> None:
        with self._lock:
            self._bindings[binding.agent_id] = binding

    def binding_for(self, agent_id: str) -> WorkspaceBinding | None:
        with self._lock:
            return self._bindings.get(agent_id)

    def acquire(self, agent_id: str, workspace: str) -> bool:
        """Chiede il lock di scrittura su un workspace; rifiuta se già occupato."""
        with self._lock:
            holder = self._locked_workspaces.get(workspace)
            if holder is not None and holder != agent_id:
                raise WorkspaceConflictError(
                    f"workspace {workspace} già in uso da {holder}"
                )
            self._locked_workspaces[workspace] = agent_id
            return True

    def release(self, agent_id: str, workspace: str) -> None:
        with self._lock:
            if self._locked_workspaces.get(workspace) == agent_id:
                del self._locked_workspaces[workspace]

    def conflicting(self, agent_a: str, agent_b: str) -> bool:
        """Vero se due agenti condividono lo stesso workspace (impedisce duplicati)."""
        with self._lock:
            wa = self._bindings.get(agent_a)
            wb = self._bindings.get(agent_b)
            if wa is None or wb is None:
                return False
            return wa.workspace == wb.workspace


class FairScheduler:
    """Coda FIFO equa con un massimo di task simultanei per agente."""

    def __init__(self, max_per_agent: int = 2):
        self.max_per_agent = max_per_agent
        self._running: dict[str, int] = {}  # agent_id -> count
        self._queue: list[dict] = []
        self._lock = Lock()

    def submit(self, agent_id: str, task_id: str) -> dict:
        with self._lock:
            running = self._running.get(agent_id, 0)
            if running < self.max_per_agent:
                self._running[agent_id] = running + 1
                return {"taskId": task_id, "status": "running"}
            self._queue.append({"agent_id": agent_id, "task_id": task_id})
            return {"taskId": task_id, "status": "queued"}

    def finish(self, agent_id: str) -> None:
        with self._lock:
            running = self._running.get(agent_id, 0)
            if running > 0:
                self._running[agent_id] = running - 1
            self._dispatch()

    def _dispatch(self) -> None:
        # Promuove i task in coda quando si libera uno slot (FIFO equa).
        for index, item in enumerate(self._queue):
            agent_id = item["agent_id"]
            if self._running.get(agent_id, 0) < self.max_per_agent:
                self._running[agent_id] = self._running.get(agent_id, 0) + 1
                self._queue.pop(index)
                return

    def running_count(self, agent_id: str) -> int:
        with self._lock:
            return self._running.get(agent_id, 0)

    def queue_length(self) -> int:
        with self._lock:
            return len(self._queue)
