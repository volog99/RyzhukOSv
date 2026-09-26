"""Facciata del Pacchetto 9: riusa guardrail e non espone credenziali."""

from __future__ import annotations

from ryzhuk_os.browser_agency import BrowserRuntime
from ryzhuk_os.local_vault import LocalAccessVault
from ryzhuk_os.perception_fabric import PerceptionGraph
from ryzhuk_os.remote_hosts import RemoteHostRegistry


class RemoteAgencyService:
    def __init__(self) -> None:
        self.hosts = RemoteHostRegistry()
        self.browser = BrowserRuntime()
        self.perception = PerceptionGraph()
        self.vault = LocalAccessVault()

    def state(self) -> dict:
        return {
            "hosts": [
                {"id": h.id, "hostname": h.hostname, "state": h.state, "group": h.group}
                for h in self.hosts.profiles()
            ],
            "browserSessions": [
                {"id": s.id, "engine": s.engine, "paused": s.paused}
                for s in self.browser.sessions()
            ],
            "vault": {
                "storage": "local-only",
                "modelAccess": "secretless",
                "apiModels": "forbidden",
            },
            "perception": {"actionability": "requires fresh multi-sensor evidence"},
        }
