"""Facciata del Pacchetto 9: riusa guardrail e non espone credenziali."""

from __future__ import annotations

from agenthub.browser_agency import BrowserRuntime
from agenthub.local_vault import LocalAccessVault
from agenthub.perception_fabric import PerceptionGraph
from agenthub.remote_hosts import RemoteHostRegistry


class RemoteAgencyService:
    def __init__(self) -> None:
        self.hosts = RemoteHostRegistry()
        self.browser = BrowserRuntime()
        self.perception = PerceptionGraph()
        self.vault = LocalAccessVault()

    def state(self) -> dict:
        return {"hosts": [{"id": h.id, "hostname": h.hostname, "state": h.state, "group": h.group} for h in self.hosts.profiles()], "browserSessions": [{"id": s.id, "engine": s.engine, "paused": s.paused} for s in self.browser.sessions()], "vault": {"storage": "local-only", "modelAccess": "secretless", "apiModels": "forbidden"}, "perception": {"actionability": "requires fresh multi-sensor evidence"}}
