"""Replay forense e controlli di emergenza.

Il replay usa un cursore immutabile sugli eventi registrati (nessuna modifica
alla trace). I controlli di emergenza (congela, revoca rete, blocca scritture,
termina GPU, esporta incidente) passano tutti dal Capability Broker: il
terminate GPU richiede una lease esplicita.
"""

from __future__ import annotations


class ReplayCursor:
    """Cursore immutabile su una sequenza di eventi; non altera la trace."""

    def __init__(self, events: list[dict]) -> None:
        self._events = tuple(events)
        self._index = -1

    def next(self) -> dict | None:
        if self._index < len(self._events) - 1:
            self._index += 1
            return self._events[self._index]
        return None

    def prev(self) -> dict | None:
        if self._index > 0:
            self._index -= 1
            return self._events[self._index]
        return None

    def jump_to(self, index: int) -> dict | None:
        if 0 <= index < len(self._events):
            self._index = index
            return self._events[self._index]
        return None

    def jump_to_anomaly(self) -> dict | None:
        for index, event in enumerate(self._events):
            if event.get("anomaly"):
                self._index = index
                return event
        return None

    def current(self) -> dict | None:
        return self._events[self._index] if self._index >= 0 else None

    def position(self) -> int:
        return self._index


class EmergencyController:
    def __init__(self, broker) -> None:
        self.broker = broker  # .check(action) -> None
        self.state: dict[str, bool] = {}

    def _run(self, action: str, key: str) -> dict:
        self.broker.check(action)
        self.state[key] = True
        return {"action": action, "active": True}

    def freeze_agent(self) -> dict:
        return self._run("freeze_agent", "frozen")

    def revoke_network(self) -> dict:
        return self._run("revoke_network", "network_revoked")

    def block_writes(self) -> dict:
        return self._run("block_writes", "writes_blocked")

    def terminate_gpu(self, lease_allows_terminate: bool) -> dict:
        if not lease_allows_terminate:
            raise PermissionError("terminate requires an explicit lease capability")
        return self._run("terminate_gpu", "gpu_terminated")

    def export_incident(self) -> dict:
        return self._run("export_incident", "incident_exported")
